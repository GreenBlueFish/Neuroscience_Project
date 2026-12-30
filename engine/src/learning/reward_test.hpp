// STDP that waits for a reward. It only proves that rules can use signals and memories of their own.
// The app does not offer it, because its numbers were never tried on a task.
// Settings: rate, w_max, tau_note.
#pragma once
#include "rule.hpp"

namespace col {

struct RewardTest : Rule {
    void prepare() override { w_max = settings[1]; notes = {settings[2]}; }

    void arrives(Batch& b) override { for (std::size_t i = 0; i < b.n; ++i) b.notes[0][i] -= b.y[i]; }
    void fires(Batch& b) override { for (std::size_t i = 0; i < b.n; ++i) b.notes[0][i] += b.x[i]; }
    void signal(const std::string& name, double value, Batch& b) override {
        if (name != "reward") return;
        for (std::size_t i = 0; i < b.n; ++i) b.w[i] += settings[0] * w_max * value * b.notes[0][i];
    }
};

}  // namespace col
