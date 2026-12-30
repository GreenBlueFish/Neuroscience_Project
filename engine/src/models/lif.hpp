// Leaky integrate and fire. Settings: C, tau_m, E_leak, threshold, reset, refractory.
#pragma once
#include "../cells.hpp"

namespace col {

struct Lif : Model {
    void slope(std::size_t n, const double* v, const double* current, double* dv) override {
        for (std::size_t c = 0; c < n; ++c)
            dv[c] = (settings[2][c] - v[c]) / settings[1][c] + current[c] / settings[0][c];
    }
    void crossed(std::size_t n, const double* v, char* out) override {
        for (std::size_t c = 0; c < n; ++c) out[c] = v[c] >= settings[3][c];
    }
    void reset(std::size_t n, double* v, const char* spiked) override {
        for (std::size_t c = 0; c < n; ++c) if (spiked[c]) v[c] = settings[4][c];
    }
    int threshold() const override { return 3; }
    bool has_jacobian() const override { return true; }
    void jacobian(std::size_t n, const double*, const double*, double* out) override {
        for (std::size_t c = 0; c < n; ++c) {
            out[c] = -1 / settings[1][c];
            out[n + c] = 1 / settings[0][c];
        }
    }
    bool linear() const override { return true; }
    void line(std::size_t n, double* a, double* c0, double* per_current) override {
        for (std::size_t c = 0; c < n; ++c) {
            a[c] = -1 / settings[1][c];
            c0[c] = settings[2][c] / settings[1][c];
            per_current[c] = 1 / settings[0][c];
        }
    }
    const Row* refractory() const override { return &settings[5]; }
};

}  // namespace col
