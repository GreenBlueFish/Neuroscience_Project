// Izhikevich 2007. Settings: C, k, v_rest, v_threshold, a, b, c, d, v_peak.
#pragma once
#include "../cells.hpp"

namespace col {

struct Izhikevich : Model {
    Izhikevich() { variables = 2; }
    const double* of(int k) const { return settings[k].data(); }

    void begin(std::size_t n, double* y) override {
        for (std::size_t i = 0; i < n; ++i) y[n + i] = settings[5][i] * (y[i] - settings[2][i]);
    }
    void slope(std::size_t n, const double* y, const double* current, double* dy) override {
        const double *C = of(0), *k = of(1), *rest = of(2), *thr = of(3), *a = of(4), *b = of(5);
        for (std::size_t i = 0; i < n; ++i) {
            double v = y[i], u = y[n + i];
            dy[i] = (k[i] * (v - rest[i]) * (v - thr[i]) - u + current[i]) / C[i];
            dy[n + i] = a[i] * (b[i] * (v - rest[i]) - u);
        }
    }
    void crossed(std::size_t n, const double* y, char* out) override {
        for (std::size_t i = 0; i < n; ++i) out[i] = y[i] >= settings[8][i];
    }
    void reset(std::size_t n, double* y, const char* spiked) override {
        for (std::size_t i = 0; i < n; ++i)
            if (spiked[i]) { y[i] = settings[6][i]; y[n + i] += settings[7][i]; }
    }
    int threshold() const override { return 3; }
    bool has_jacobian() const override { return true; }
    void jacobian(std::size_t n, const double* y, const double*, double* out) override {
        const double *C = of(0), *k = of(1), *rest = of(2), *thr = of(3), *a = of(4), *b = of(5);
        for (std::size_t i = 0; i < n; ++i) {
            out[i] = k[i] * (2 * y[i] - rest[i] - thr[i]) / C[i];
            out[n + i] = -1 / C[i];
            out[2 * n + i] = 1 / C[i];
            out[3 * n + i] = a[i] * b[i];
            out[4 * n + i] = -a[i];
            out[5 * n + i] = 0;
        }
    }
};

}  // namespace col
