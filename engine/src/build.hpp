// Draws the synapses of one wire.
#pragma once
#include <algorithm>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>
#include "random.hpp"

namespace col {

struct Synapses {
    std::vector<u64> source, target;    // counted inside the wire's two ends
};

// `first_from` and `first_to` are places in the whole network. A cell is its own
// partner where the two agree, which only counts when `self` is false.
struct Ends {
    u64 first_from, n_from, first_to, n_to;
    bool self;
    bool own(u64 s, u64 t) const { return !self && first_from + s == first_to + t; }
    bool has_own_target(u64 s) const {
        return !self && first_from + s >= first_to && first_from + s < first_to + n_to;
    }
    bool has_own_source(u64 t) const {
        return !self && first_to + t >= first_from && first_to + t < first_from + n_from;
    }
};

inline Synapses every_pair(const Ends& e) {
    Synapses out;
    for (u64 s = 0; s < e.n_from; ++s)
        for (u64 t = 0; t < e.n_to; ++t)
            if (!e.own(s, t)) { out.source.push_back(s); out.target.push_back(t); }
    return out;
}

// Walks through all pairs, jumping over the ones that are not picked.
inline Synapses random_pairs(const Ends& e, u64 key, double p) {
    if (p >= 1) return every_pair(e);
    Synapses out;
    if (p <= 0) return out;
    const double scale = 1 / log_one_minus(p);
    u64 s = 0, place = 0;               // place counts targets of s, leaving out itself
    for (u64 i = 0; s < e.n_from; ++i) {
        double jump = std::floor(natural_log(uniform(key, i)) * scale);
        if (jump >= 9e18) break;
        place += u64(jump);
        for (; s < e.n_from; ++s) {     // carry on into the next sources
            u64 row = e.n_to - e.has_own_target(s);
            if (place < row) break;
            place -= row;
        }
        if (s == e.n_from) break;
        u64 t = place;
        if (e.has_own_target(s) && t >= e.first_from + s - e.first_to) ++t;
        out.source.push_back(s);
        out.target.push_back(t);
        ++place;
    }
    return out;
}

inline Synapses random_multi(const Ends& e, u64 key, u64 total) {
    Synapses out;
    out.source.reserve(total);
    out.target.reserve(total);
    for (u64 i = 0; i < total; ++i)
        for (u64 tries = 0;; ++tries) {
            Pair u = uniforms(key, i, tries);
            u64 s = u64(u.first * double(e.n_from)), t = u64(u.second * double(e.n_to));
            if (e.own(s, t)) continue;
            out.source.push_back(s);
            out.target.push_back(t);
            break;
        }
    return out;
}

// Every cell on one side picks `count` different partners on the other.
inline Synapses fixed(const Ends& e, u64 key, u64 count, bool in) {
    Synapses out;
    const u64 cells = in ? e.n_to : e.n_from, partners = in ? e.n_from : e.n_to;
    std::vector<char> taken(partners, 0);
    std::vector<u64> picked;
    for (u64 c = 0; c < cells; ++c) {
        u64 possible = partners - (in ? e.has_own_source(c) : e.has_own_target(c));
        if (count > possible)
            throw std::domain_error("count is " + std::to_string(count) + ", but a cell has only " +
                                    std::to_string(possible) + " possible partners");
        picked.clear();
        for (u64 tries = 0; picked.size() < count; ++tries) {
            u64 other = u64(uniform(key, c, tries) * double(partners));
            if (taken[other] || (in ? e.own(other, c) : e.own(c, other))) continue;
            taken[other] = 1;
            picked.push_back(other);
        }
        for (u64 other : picked) {
            taken[other] = 0;
            out.source.push_back(in ? other : c);
            out.target.push_back(in ? c : other);
        }
    }
    return out;
}

inline Synapses one_to_one(const Ends& e) {
    Synapses out;
    for (u64 s = 0; s < e.n_from; ++s)
        if (!e.own(s, s)) { out.source.push_back(s); out.target.push_back(s); }
    return out;
}

inline Synapses draw(const std::string& rule, const Ends& e, u64 key, double p, u64 count) {
    if (rule == "all") return every_pair(e);
    if (rule == "random") return random_pairs(e, key, p);
    if (rule == "random_multi") return random_multi(e, key, count);
    if (rule == "fixed_in") return fixed(e, key, count, true);
    if (rule == "fixed_out") return fixed(e, key, count, false);
    if (rule == "one_to_one") return one_to_one(e);
    throw std::invalid_argument("unknown wiring rule " + rule);
}

}  // namespace col
