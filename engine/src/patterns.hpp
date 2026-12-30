// Makes chosen cells of a group fire, round after round. What happens in a round depends only on
// its number and the seed, so going back in time needs nothing to be remembered.
#pragma once
#include <algorithm>
#include <vector>
#include "random.hpp"

namespace col {

struct Pattern {
    struct Piece { int population; u64 shift, count; };         // a stretch of the group's cells
    std::vector<Piece> pieces;
    u64 cells = 0, key = 0;
    long long begin = 0, every = 1;     // in steps

    std::vector<std::vector<u64>> sets; // the cells of each pattern. Every round plays one of them
    std::vector<long long> when;        // when each place in a set fires, or empty for a random moment
    bool shuffle = false;               // give those places to the cells of the set at random, every round
    bool at_once = false;               // the whole set fires at one random moment
    double hit = 1;                     // the chance that a cell of the set fires
    long long width = 1;                // random moments are within this many steps
    double stray_in = 0, stray_out = 0; // the chance of one more spike, for cells of the set and for others
    long long stray_width = 1;

    struct Round { u64 set = 0; std::vector<long long> step; std::vector<u64> cell; };

    long long number(long long step) const { return step < begin ? -1 : (step - begin) / every; }

    // The spikes of round `r`. Their steps count from the start of the round.
    Round round(long long r) const {
        enum Draw { hits, moment, strays, stray_moment, draws };
        auto random = [&](u64 cell, Draw what) { return uniform(key, 1 + cell * draws + what, u64(r)); };
        auto within = [&](double u, long long steps) { return std::min((long long)(u * double(steps)), steps - 1); };
        Round out;
        out.set = std::min(u64(uniform(key, 0, u64(r)) * double(sets.size())), u64(sets.size() - 1));
        const auto& set = sets[out.set];
        const long long together = within(uniform(key, 0, u64(r) | (1ull << 63)), width);
        std::vector<u64> order = set;
        if (shuffle)
            std::sort(order.begin(), order.end(), [&](u64 a, u64 b) {
                const double x = random(a, moment), y = random(b, moment);
                return x != y ? x < y : a < b;
            });
        std::vector<char> in_set(cells, 0);
        for (std::size_t i = 0; i < order.size(); ++i) {
            const u64 c = order[i];
            in_set[c] = 1;
            if (random(c, hits) >= hit) continue;
            out.step.push_back(at_once ? together : when.empty() ? within(random(c, moment), width) : when[i]);
            out.cell.push_back(c);
        }
        for (u64 c = 0; c < cells; ++c) {
            const double chance = in_set[c] ? stray_in : stray_out;
            if (chance <= 0 || random(c, strays) >= chance) continue;
            out.step.push_back(within(random(c, stray_moment), stray_width));
            out.cell.push_back(c);
        }
        return out;
    }

    // The spikes of the round that `step` is in. It is worked out once and kept.
    const Round& at(long long step) {
        const long long r = number(step);
        if (r != kept_number) { kept = round(r); kept_number = r; }
        return kept;
    }
    void changed() { kept_number = -1; }

private:
    Round kept;
    long long kept_number = -1;
};

}  // namespace col
