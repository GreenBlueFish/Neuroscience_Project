// One population: its voltages, synaptic currents and dendrite.
//
// Everything is stored as rows of n cells. The rows of `y` are the model's own
// variables, with the soma voltage first, and then one voltage for each dendrite piece.
#pragma once
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#include "random.hpp"

namespace col {

using Row = std::vector<double>;
struct Cells;

// A neuron model. Each call works on every cell of the population at once.
struct Model {
    std::vector<Row> settings;
    int variables = 1;                  // the soma voltage and any others

    virtual ~Model() = default;
    // Fills in where the variables after the voltage start.
    virtual void begin(std::size_t, double*) {}
    // How fast each variable changes, for this input current in pA.
    virtual void slope(std::size_t n, const double* y, const double* current, double* dy) = 0;
    // Marks the cells at or above threshold.
    virtual void crossed(std::size_t n, const double* y, char* out) = 0;
    // Resets the marked cells.
    virtual void reset(std::size_t n, double* y, const char* spiked) = 0;
    // Slope of each variable against every variable, then against the current. Rows of n.
    virtual bool has_jacobian() const { return false; }
    virtual void jacobian(std::size_t, const double*, const double*, double*) {}
    // For a model with dv/dt = a v + c + current / C. Rows of n.
    virtual bool linear() const { return false; }
    virtual void line(std::size_t, double*, double*, double*) {}
    virtual const Row* refractory() const { return nullptr; }
    // Which setting is the threshold that can be raised, or -1.
    virtual int threshold() const { return -1; }
    virtual void set_threshold(const Row& to) { settings[threshold()] = to; }
};

// A numerical method. It moves every cell forward by one full step.
struct Solver {
    virtual ~Solver() = default;
    virtual void check(const Cells&) const {}               // throws if it cannot do this model
    virtual void prepare(Cells&) {}                         // after settings change
    virtual double largest_step(Cells&) { return INFINITY; }
    virtual void step(Cells&) = 0;
};

// One kind of synaptic current onto one part of the cell.
struct Channel {
    int part;
    bool alpha;
    double tau;
    Row a, b;                           // the current, and for alpha what is still rising
    double kick() const { return alpha ? 2.718281828459045235 / tau : 1; }
};

struct Cells {
    std::size_t n = 0;
    int pieces = 0;                     // dendrite pieces, so parts - 1
    double h = 0.1;
    std::unique_ptr<Model> model;
    std::unique_ptr<Solver> solver;
    Row y, extra, now;                  // extra: steady input to each part. now: total current
    Row leak, capacitance, link_soma, link, rest;           // of one dendrite piece
    std::vector<Channel> channels;
    std::vector<int> hold;              // refractory steps left
    std::vector<char> spiked;
    std::vector<char> made;             // cells told to fire in the next step, or empty
    bool has_extra = false;
    Row raised, raise_by, raise_fade;   // the adaptive threshold: how far up each cell's is, in mV
    Row threshold, threshold_now;       // without that, and with it

    int variables() const { return model->variables; }
    int rows() const { return variables() + pieces; }
    double* row(int r) { return y.data() + r * n; }

    void start(double step, std::unique_ptr<Solver> method, Row first) {
        h = step;
        solver = std::move(method);
        y = std::move(first);
        model->begin(n, y.data());
        extra.assign((1 + pieces) * n, 0);
        now.assign((1 + pieces) * n, 0);
        hold.assign(n, 0);
        spiked.assign(n, 0);
        solver->check(*this);
        refresh();
    }

    void refresh() {
        solver->prepare(*this);
        double limit = solver->largest_step(*this);
        if (h > limit)
        {
            char text[32];
            std::snprintf(text, sizeof text, "%.17g", limit);
            throw std::domain_error(text);
        }
    }

    int channel(int part, bool alpha, double tau) {
        for (std::size_t k = 0; k < channels.size(); ++k)
            if (channels[k].part == part && channels[k].alpha == alpha && channels[k].tau == tau)
                return int(k);
        channels.push_back({part, alpha, tau, Row(n, 0), Row(alpha ? n : 0, 0)});
        return int(channels.size()) - 1;
    }

    // Total current onto each part, at a fraction of the way through the step.
    void currents(double fraction) {
        now = extra;
        for (auto& ch : channels) {
            double* out = now.data() + ch.part * n;
            double t = fraction * h, fade = std::exp(-t / ch.tau);
            for (std::size_t c = 0; c < n; ++c) out[c] += fade * ch.a[c];
            if (ch.alpha) for (std::size_t c = 0; c < n; ++c) out[c] += fade * t * ch.b[c];
        }
    }

    // The average over the step, so no charge is lost.
    void average_currents() {
        now = extra;
        for (auto& ch : channels) {
            double* out = now.data() + ch.part * n;
            double fade = std::exp(-h / ch.tau), area = ch.tau * (1 - fade);
            for (std::size_t c = 0; c < n; ++c) out[c] += area / h * ch.a[c];
            if (ch.alpha)
                for (std::size_t c = 0; c < n; ++c) out[c] += ch.tau * (area - h * fade) / h * ch.b[c];
        }
    }

    // Slope of every row, using `now` as the input. `soma` is room for one row.
    void slope(const double* at, double* dy, Row& soma) {
        soma.assign(now.begin(), now.begin() + n);
        const double* d = at + variables() * n;
        double* dd = dy + variables() * n;
        if (pieces)
            for (std::size_t c = 0; c < n; ++c) soma[c] += link_soma[c] * (d[c] - at[c]);
        model->slope(n, at, soma.data(), dy);
        for (std::size_t c = 0; c < n; ++c) if (hold[c]) dy[c] = 0;
        for (int p = 0; p < pieces; ++p)
            for (std::size_t c = 0; c < n; ++c) {
                double v = d[p * n + c], in = now[(p + 1) * n + c] - leak[c] * (v - rest[c]);
                in += p ? link[c] * (d[(p - 1) * n + c] - v) : link_soma[c] * (at[c] - v);
                if (p + 1 < pieces) in += link[c] * (d[(p + 1) * n + c] - v);
                dd[p * n + c] = in / capacitance[c];
            }
    }

    // The fastest rate of change in 1/ms, from above. For explicit solvers.
    double fastest() {
        Row jac;
        const int m = variables();
        double top = 0;
        if (model->has_jacobian()) {
            jac.resize(m * (m + 1) * n);
            Row zero(n, 0);
            model->jacobian(n, y.data(), zero.data(), jac.data());
        }
        for (std::size_t c = 0; c < n; ++c) {
            if (!jac.empty()) {
                double rate = std::fabs(jac[c]);
                if (pieces) rate += 2 * link_soma[c] * std::fabs(jac[m * n + c]);   // against current
                top = std::max(top, rate);
            }
            for (int p = 0; p < pieces; ++p) {
                double links = (p ? link[c] : link_soma[c]) + (p + 1 < pieces ? link[c] : 0);
                top = std::max(top, (leak[c] + 2 * links) / capacitance[c]);
            }
        }
        return top;
    }

    // Part three of a step: voltages and currents move forward by h.
    void advance() {
        solver->step(*this);
        for (auto& ch : channels) {
            double fade = std::exp(-h / ch.tau);
            if (ch.alpha)
                for (std::size_t c = 0; c < n; ++c) {
                    ch.a[c] = fade * (ch.a[c] + h * ch.b[c]);
                    ch.b[c] *= fade;
                }
            else
                for (std::size_t c = 0; c < n; ++c) ch.a[c] *= fade;
        }
    }

    // Fades the adaptive threshold. The model then sees the threshold it adds up to.
    void move_threshold() {
        if (raised.empty()) return;
        for (std::size_t c = 0; c < n; ++c) {
            raised[c] *= raise_fade[c];
            threshold_now[c] = threshold[c] + raised[c];
        }
        model->set_threshold(threshold_now);
    }

    // With no rows, the threshold no longer adapts. `fade` is what is left after one step.
    void adapt(Row by, Row fade) {
        if (raised.empty() && by.empty()) return;
        if (raised.empty()) {
            threshold = model->settings[model->threshold()];
            raised.assign(n, 0);
        }
        raise_by = std::move(by); raise_fade = std::move(fade);
        if (raise_by.empty()) { model->set_threshold(threshold); raised.clear(); }
        threshold_now.resize(n);
    }

    // The settings were replaced, so the threshold among them is the one without the raise.
    void new_threshold() { if (!raised.empty()) threshold = model->settings[model->threshold()]; }

    void make_fire(u64 cell) {
        if (made.empty()) made.assign(n, 0);
        made.at(cell) = 1;
    }

    // Part four: find spikes, reset those cells and start their refractory period.
    void find_spikes(std::vector<u32>& out) {
        const std::size_t before = out.size();
        model->crossed(n, y.data(), spiked.data());
        if (!made.empty()) {
            for (std::size_t c = 0; c < n; ++c) spiked[c] |= made[c];
            made.clear();
        }
        const Row* wait = model->refractory();
        for (std::size_t c = 0; c < n; ++c) {
            if (hold[c]) { --hold[c]; spiked[c] = 0; }
            if (!spiked[c]) continue;
            out.push_back(u32(c));
            if (!raised.empty()) raised[c] += raise_by[c];
            if (wait) hold[c] = int(std::floor((*wait)[c] / h + 0.5));
        }
        if (out.size() > before) model->reset(n, y.data(), spiked.data());
    }
};

}  // namespace col
