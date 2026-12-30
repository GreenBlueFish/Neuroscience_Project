// Short-term change: connections that tire or build up within a burst, after Tsodyks and Markram.
// One supply R and one release u for each source cell of a wire.
#pragma once
#include <algorithm>
#include <vector>
#include "random.hpp"

namespace col {

struct ShortTerm {
    double U = 0, recover = 1, build_up = 0;            // times in steps. A U of 0 is off
    std::vector<double> R, u;
    std::vector<long long> seen;

    bool on() const { return U > 0; }

    void use(double new_U, double new_recover, double new_build_up, u64 cells) {
        U = new_U; recover = new_recover; build_up = new_build_up;
        if (R.size() != cells) { R.resize(cells); u.resize(cells); seen.resize(cells); rest(); }
    }

    void rest() {
        std::fill(R.begin(), R.end(), 1.0);
        std::fill(u.begin(), u.end(), 0.0);
        std::fill(seen.begin(), seen.end(), 0);
    }

    // How large a spike of this cell is. The first one after a long rest has a size of 1.
    double spike(u64 cell, long long now) {
        const double gone = double(now - seen[cell]);
        double r = 1 - (1 - R[cell]) * std::exp(-gone / recover);
        double release = build_up > 0 ? u[cell] * std::exp(-gone / build_up) : 0;
        release += U * (1 - release);
        R[cell] = r - release * r;
        u[cell] = release;
        seen[cell] = now;
        return r * release / U;
    }
};

}  // namespace col
