// The exact answer between spikes, from a matrix exponential. Only for linear models.
#pragma once
#include "../cells.hpp"

namespace col {

using Matrix = std::vector<double>;     // square, row by row

inline Matrix multiply(const Matrix& a, const Matrix& b, int n) {
    Matrix out(n * n, 0);
    for (int i = 0; i < n; ++i)
        for (int k = 0; k < n; ++k)
            if (double x = a[i * n + k]; x != 0)
                for (int j = 0; j < n; ++j) out[i * n + j] += x * b[k * n + j];
    return out;
}

inline Matrix exponential(Matrix a, int n) {
    double size = 0;
    for (int i = 0; i < n; ++i) {
        double sum = 0;
        for (int j = 0; j < n; ++j) sum += std::fabs(a[i * n + j]);
        size = std::max(size, sum);
    }
    int halvings = 0;
    for (; size > 0.25; size /= 2) ++halvings;
    for (double& x : a) x = std::ldexp(x, -halvings);
    Matrix out(n * n, 0);
    for (int i = 0; i < n; ++i) out[i * n + i] = 1;
    for (int k = 14; k >= 1; --k) {     // 1 + a (1 + a/2 (1 + a/3 (...)))
        out = multiply(a, out, n);
        for (double& x : out) x /= k;
        for (int i = 0; i < n; ++i) out[i * n + i] += 1;
    }
    while (halvings--) out = multiply(out, out, n);
    return out;
}

struct Exact : Solver {
    // For new part i: from old part j, from steady current onto j, from each channel's
    // a and b, and a constant. One set if every cell is alike, otherwise one for each cell.
    struct Set { std::vector<Row> old, steady, a, b, constant; };
    Set free, held;                     // held: the soma is kept at its reset voltage
    int stride = 0;
    Row before, line_a, line_c, line_i;

    void check(const Cells& cells) const override {
        if (!cells.model->linear()) throw std::invalid_argument("only works for lif");
    }

    static bool alike(const Row& row) {
        for (double x : row) if (x != row[0]) return false;
        return true;
    }

    void prepare(Cells& cells) override {
        const std::size_t n = cells.n;
        line_a.resize(n); line_c.resize(n); line_i.resize(n);
        cells.model->line(n, line_a.data(), line_c.data(), line_i.data());
        bool same = true;
        for (const Row* row : {&line_a, &line_c, &line_i, &cells.leak, &cells.capacitance,
                               &cells.link_soma, &cells.link, &cells.rest})
            same = same && alike(*row);
        stride = same ? 0 : 1;
        const int parts = 1 + cells.pieces, ch = int(cells.channels.size());
        const std::size_t sets = n == 0 ? 0 : same ? 1 : n;
        for (Set* set : {&free, &held}) {
            set->old.assign(parts * parts, Row(sets));
            set->steady.assign(parts * parts, Row(sets));
            set->a.assign(parts * ch, Row(sets));
            set->b.assign(parts * ch, Row(sets));
            set->constant.assign(parts, Row(sets));
            for (std::size_t c = 0; c < sets; ++c) fill(cells, *set, c, set == &held);
        }
    }

    // Puts voltages, steady currents and channels in one matrix and takes its exponential.
    void fill(const Cells& cells, Set& set, std::size_t c, bool hold) {
        const int parts = 1 + cells.pieces, ch = int(cells.channels.size()), size = 2 * parts + 2 * ch;
        Matrix m(size * size, 0);
        auto at = [&](int i, int j) -> double& { return m[i * size + j]; };
        Row push(parts), per(parts);
        for (int i = 0; i < parts; ++i) {
            if (i == 0 && hold) continue;
            per[i] = i ? 1 / cells.capacitance[c] : line_i[c];
            push[i] = i ? cells.leak[c] * cells.rest[c] : line_c[c] / line_i[c];
            at(i, i) = i ? -cells.leak[c] * per[i] : line_a[c];
            for (int j : {i - 1, i + 1}) {
                if (j < 0 || j >= parts) continue;
                double g = (i == 0 || j == 0 ? cells.link_soma[c] : cells.link[c]) * per[i];
                at(i, j) = g;
                at(i, i) -= g;
            }
            at(i, parts + i) = per[i];
        }
        for (int k = 0; k < ch; ++k) {
            const Channel& channel = cells.channels[k];
            int a = 2 * parts + 2 * k, b = a + 1;
            at(channel.part, a) = per[channel.part];
            at(a, a) = at(b, b) = -1 / channel.tau;
            at(a, b) = 1;
        }
        for (double& x : m) x *= cells.h;
        m = exponential(std::move(m), size);
        for (int i = 0; i < parts; ++i) {
            set.constant[i][c] = 0;
            for (int j = 0; j < parts; ++j) {
                set.old[i * parts + j][c] = at(i, j);
                set.steady[i * parts + j][c] = at(i, parts + j);
                set.constant[i][c] += at(i, parts + j) * push[j];
            }
            for (int k = 0; k < ch; ++k) {
                set.a[i * ch + k][c] = at(i, 2 * parts + 2 * k);
                set.b[i * ch + k][c] = at(i, 2 * parts + 2 * k + 1);
            }
        }
    }

    void step(Cells& cells) override {
        const std::size_t n = cells.n;
        const int parts = 1 + cells.pieces, ch = int(cells.channels.size()), s = stride;
        before = cells.y;
        auto add = [&](double* out, const Row& by, const double* from) {
            const double* w = by.data();
            if (s) for (std::size_t c = 0; c < n; ++c) out[c] += w[c] * from[c];
            else { double x = n ? w[0] : 0; for (std::size_t c = 0; c < n; ++c) out[c] += x * from[c]; }
        };
        for (int i = 0; i < parts; ++i) {
            double* out = cells.row(i);
            for (std::size_t c = 0; c < n; ++c) out[c] = free.constant[i][c * s];
            for (int j = 0; j < parts; ++j) {
                add(out, free.old[i * parts + j], before.data() + j * n);
                if (cells.has_extra) add(out, free.steady[i * parts + j], cells.extra.data() + j * n);
            }
            for (int k = 0; k < ch; ++k) {
                add(out, free.a[i * ch + k], cells.channels[k].a.data());
                if (cells.channels[k].alpha) add(out, free.b[i * ch + k], cells.channels[k].b.data());
            }
        }
        for (std::size_t c = 0; c < n; ++c) {
            if (!cells.hold[c]) continue;
            for (int i = 0; i < parts; ++i) {
                double sum = held.constant[i][c * s];
                for (int j = 0; j < parts; ++j) {
                    sum += held.old[i * parts + j][c * s] * before[j * n + c];
                    sum += held.steady[i * parts + j][c * s] * cells.extra[j * n + c];
                }
                for (int k = 0; k < ch; ++k) {
                    sum += held.a[i * ch + k][c * s] * cells.channels[k].a[c];
                    if (cells.channels[k].alpha) sum += held.b[i * ch + k][c * s] * cells.channels[k].b[c];
                }
                cells.y[i * n + c] = i ? sum : before[c];
            }
        }
    }
};

}  // namespace col
