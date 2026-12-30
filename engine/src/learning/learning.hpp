// Everything a wire remembers while it learns, and when its rule is asked.
#pragma once
#include <algorithm>
#include <memory>
#include <numeric>
#include <stdexcept>
#include "rule.hpp"

namespace col {

using Row = std::vector<double>;

// One value for each connection or cell, which fades by itself. Nothing is computed until it is
// looked at: each value keeps the step at which it was right.
struct Fading {
    Row value;
    std::vector<long long> seen;
    double tau = 0;                     // in steps. 0 is never
    Row left;                           // what is left after so many steps, because this is looked up a lot

    void fade_with(double steps) {
        tau = steps;
        left.resize(tau > 0 ? 4096 : 0);
        for (std::size_t d = 0; d < left.size(); ++d) left[d] = std::exp(-double(d) / tau);
    }
    void start(std::size_t n, long long now) { value.assign(n, 0); seen.assign(n, now); }
    double at(u64 k, long long now) const {
        const u64 gone = u64(now - seen[k]);
        if (tau <= 0 || gone == 0) return value[k];
        return value[k] * (gone < left.size() ? left[gone] : std::exp(-double(gone) / tau));
    }
    void set(u64 k, long long now, double to) { value[k] = to; seen[k] = now; }
};

struct Learning {
    std::unique_ptr<Rule> rule;
    bool on = true;                     // the Learning switch. x and y are kept up to date even when off
    Fading x, y;
    std::vector<Fading> notes, cell;
    std::vector<float> first;           // the weights at the start, only to compare with
    std::vector<u64> in_start, in_list;                 // which connections go to each cell

    // `target` gives the cell that a connection goes to.
    template <class Target> void start(Row& weight, u64 cells, Target target, long long now) {
        first.assign(weight.begin(), weight.end());
        in_start.assign(cells + 1, 0);
        for (u64 k = 0; k < weight.size(); ++k) ++in_start[target(k) + 1];
        std::partial_sum(in_start.begin(), in_start.end(), in_start.begin());
        std::vector<u64> next(in_start.begin(), in_start.end() - 1);
        in_list.resize(weight.size());
        for (u64 k = 0; k < weight.size(); ++k) in_list[next[target(k)]++] = k;
        blank(now);
    }

    // Forgets every recent spike, but no weight.
    void blank(long long now) {
        const std::size_t cells = in_start.size() - 1;
        x.start(in_list.size(), now);
        y.start(cells, now);
        for (auto& row : notes) row.start(in_list.size(), now);
        for (auto& row : cell) row.start(cells, now);
    }

    void use(std::unique_ptr<Rule> new_rule, Row& weight, double h, long long now) {
        const bool same = rule && rule->notes.size() == new_rule->notes.size()
                          && rule->cell.size() == new_rule->cell.size();
        rule = std::move(new_rule);
        notes.resize(rule->notes.size());
        cell.resize(rule->cell.size());
        x.fade_with(rule->tau_x / h);
        y.fade_with(rule->tau_y / h);
        for (std::size_t r = 0; r < notes.size(); ++r) notes[r].fade_with(rule->notes[r] / h);
        for (std::size_t r = 0; r < cell.size(); ++r) cell[r].fade_with(rule->cell[r] / h);
        if (!same && !in_start.empty()) blank(now);
        hold(weight);
    }

    void hold(Row& weight) const {
        for (double& w : weight) w = bounded(w);
    }

    // Spikes reached the connections `ids`, which go to the cells `to`.
    void arrived(Row& weight, const std::vector<u64>& ids, const std::vector<u64>& to, long long now) {
        if (on) ask(weight, ids, to, now, [&](Batch& b) { rule->arrives(b); });
        for (u64 k : ids) x.set(k, now, x.at(k, now) + 1);
    }

    void fired(Row& weight, const std::vector<u64>& cells, long long now) {
        if (cells.empty()) return;
        if (on) {
            some.clear(); some_to.clear();
            for (u64 c : cells)
                for (u64 i = in_start[c]; i < in_start[c + 1]; ++i) {
                    some.push_back(in_list[i]);
                    some_to.push_back(c);
                }
            ask(weight, some, some_to, now, [&](Batch& b) { rule->fires(b); });
            tell_cells(cells, now);
        }
        for (u64 c : cells) y.set(c, now, y.at(c, now) + 1);
    }

    void signal(Row& weight, const std::string& name, double value, long long now) {
        if (!on) return;
        some.clear(); some_to.clear();
        for (u64 c = 0; c + 1 < in_start.size(); ++c)
            for (u64 i = in_start[c]; i < in_start[c + 1]; ++i) {
                some.push_back(in_list[i]);
                some_to.push_back(c);
            }
        ask(weight, some, some_to, now, [&](Batch& b) { rule->signal(name, value, b); });
    }

private:
    std::vector<u64> some, some_to;
    Row w, now_x, now_y;
    std::vector<Row> now_notes, now_cell;

    double bounded(double w) const { return std::min(std::max(w, 0.0), rule->w_max); }

    // Lays out what the rule needs in rows, asks it, and takes back the weights and memories.
    template <class Call>
    void ask(Row& weight, const std::vector<u64>& ids, const std::vector<u64>& to, long long now, Call call) {
        Batch b;
        b.n = ids.size();
        if (!b.n) return;
        w.resize(b.n); now_x.resize(b.n); now_y.resize(b.n);
        now_notes.resize(notes.size()); now_cell.resize(cell.size());
        for (std::size_t i = 0; i < b.n; ++i) {
            w[i] = weight[ids[i]];
            now_x[i] = x.at(ids[i], now);
            now_y[i] = y.at(to[i], now);
        }
        for (std::size_t r = 0; r < notes.size(); ++r) {
            now_notes[r].resize(b.n);
            for (std::size_t i = 0; i < b.n; ++i) now_notes[r][i] = notes[r].at(ids[i], now);
            b.notes.push_back(now_notes[r].data());
        }
        for (std::size_t r = 0; r < cell.size(); ++r) {
            now_cell[r].resize(b.n);
            for (std::size_t i = 0; i < b.n; ++i) now_cell[r][i] = cell[r].at(to[i], now);
            b.cell.push_back(now_cell[r].data());
        }
        b.w = w.data(); b.x = now_x.data(); b.y = now_y.data();
        call(b);
        for (std::size_t i = 0; i < b.n; ++i) {
            if (std::isnan(w[i])) throw std::runtime_error("the learning rule gave a weight that is not a number");
            weight[ids[i]] = bounded(w[i]);
        }
        for (std::size_t r = 0; r < notes.size(); ++r)
            for (std::size_t i = 0; i < b.n; ++i) notes[r].set(ids[i], now, now_notes[r][i]);
    }

    void tell_cells(const std::vector<u64>& cells, long long now) {
        if (cell.empty()) return;
        Batch b;
        b.n = cells.size();
        now_y.resize(b.n); now_cell.resize(cell.size());
        for (std::size_t i = 0; i < b.n; ++i) now_y[i] = y.at(cells[i], now);
        b.y = now_y.data();
        for (std::size_t r = 0; r < cell.size(); ++r) {
            now_cell[r].resize(b.n);
            for (std::size_t i = 0; i < b.n; ++i) now_cell[r][i] = cell[r].at(cells[i], now);
            b.cell.push_back(now_cell[r].data());
        }
        rule->cell_fired(b);
        for (std::size_t r = 0; r < cell.size(); ++r)
            for (std::size_t i = 0; i < b.n; ++i) cell[r].set(cells[i], now, now_cell[r][i]);
    }
};

}  // namespace col
