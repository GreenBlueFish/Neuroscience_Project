// The whole network, and one time step of it.
#pragma once
#include "build.hpp"
#include "cells.hpp"
#include "learning/learning.hpp"
#include "patterns.hpp"
#include "short_term.hpp"

namespace col {

// Part of a wire's target: these cells are in this population, reached through this channel.
struct Landing {
    u64 end;                            // one past the last target, counted in the wire
    int population;
    u64 shift;                          // place in the population of the wire's first target
    int channel;
};

// A stretch of a wire's source inside one population.
struct Origin {
    int population;
    u64 first, count;                   // which cells of the population
    u64 shift;                          // place in the wire of the first of them
};

// All synapses of one wire, sorted by source and then by delay.
struct Wire {
    std::vector<Origin> origins;
    std::vector<Landing> landings;
    double sign = 1;
    std::vector<u64> start;             // where each source's synapses begin
    std::vector<u32> target32;
    std::vector<u64> target64;          // used only when there are more than 32 bits of targets
    std::vector<u32> delay;
    std::vector<double> weight;

    // A spike on its way. `next` is the first synapse it has not reached yet.
    struct Travelling { u64 source; long long step; u64 next; double size; };
    std::vector<Travelling> travelling;

    std::unique_ptr<Learning> learning;                 // or nothing, for a wire that does not learn
    ShortTerm short_term;

    u32 most = 0;                       // the longest delay, kept because the lists can be huge
    u32 longest() const { return most; }

    u64 target(u64 k) const { return target64.empty() ? target32[k] : target64[k]; }

    // Each list is let go as soon as it is used, because they can be very large.
    // Gives back where each connection was before.
    std::vector<u64> sort(std::vector<u64> source, std::vector<u64> to, std::vector<double> w,
              std::vector<u32> d, u64 n_from, bool wide) {
        const u64 count = source.size();
        start.assign(n_from + 1, 0);
        for (u64 s : source) ++start[s + 1];
        std::partial_sum(start.begin(), start.end(), start.begin());
        std::vector<u64> order(count), next(start.begin(), start.end() - 1);
        for (u64 k = 0; k < count; ++k) order[next[source[k]]++] = k;
        source = {};
        for (u64 s = 0; s < n_from; ++s)
            std::sort(order.begin() + start[s], order.begin() + start[s + 1],
                      [&](u64 a, u64 b) { return d[a] != d[b] ? d[a] < d[b] : a < b; });
        target32.clear(); target64.clear();
        if (wide) target64.resize(count); else target32.resize(count);
        for (u64 k = 0; k < count; ++k)
            if (wide) target64[k] = to[order[k]]; else target32[k] = u32(to[order[k]]);
        to = {};
        weight.resize(count);
        for (u64 k = 0; k < count; ++k) weight[k] = w[order[k]];
        w = {};
        delay.resize(count);
        for (u64 k = 0; k < count; ++k) delay[k] = d[order[k]];
        most = count ? *std::max_element(delay.begin(), delay.end()) : 0;
        return order;
    }
};

// Background or a stimulator reaching one population. Every setting has a value per cell.
struct Input {
    enum Kind { spikes, current, pulse } kind;
    int population, part, channel;
    u64 first, count, shift;            // cells of the population, and the first one's place in the wire
    std::vector<u64> keys;              // one for each draw that a large mean is split into
    Row size, weight, begin, end;       // size is spikes per step, or pA. begin and end are steps
};

// Listens to one cell. It has one row for each step after `from`. A population of -1 is taken away.
struct Probe { int population; u64 cell; Row record; long long from; };

// What a population's cells are doing, enough to carry on from exactly.
struct State {
    long long step;
    std::vector<Row> y;
    std::vector<std::vector<int>> hold;
    std::vector<std::vector<Channel>> channels;
    std::vector<Row> raised;            // the adaptive thresholds
    std::vector<std::vector<Wire::Travelling>> travelling;      // for each wire
    std::vector<ShortTerm> short_term;
};

struct Network {
    double h;
    long long now = 0;                  // steps done
    std::vector<std::unique_ptr<Cells>> populations;
    std::vector<std::vector<u32>> spikes;               // every kept spike of each population
    std::vector<std::vector<u64>> spikes_until;         // how many of those there were after each step
    long long kept_from = 0;            // spikes up to this step are dropped. It is row 0 of spikes_until
    std::vector<Wire> wires;
    std::vector<Input> inputs;
    std::vector<Pattern> patterns;
    std::vector<Probe> probes;

    explicit Network(double step) : h(step) {}

    int add(std::unique_ptr<Cells> cells) {
        populations.push_back(std::move(cells));
        spikes.emplace_back();
        spikes_until.push_back(std::vector<u64>(now - kept_from + 1, 0));
        return int(populations.size()) - 1;
    }

    void run(long long steps) { while (steps-- > 0) step(); }

    void step() {
        for (Wire& wire : wires) arrive(wire);
        ++now;
        for (auto& cells : populations)
            if (cells->has_extra) std::fill(cells->extra.begin(), cells->extra.end(), 0.0);
        for (Input& input : inputs) apply(input);
        for (Pattern& pattern : patterns) play(pattern);
        for (std::size_t p = 0; p < populations.size(); ++p) {
            populations[p]->move_threshold();
            populations[p]->advance();
            populations[p]->find_spikes(spikes[p]);
            spikes_until[p].push_back(spikes[p].size());
        }
        for (Wire& wire : wires) if (wire.learning) wire.learning->fired(wire.weight, fired_targets(wire), now);
        for (Wire& wire : wires) send(wire, now);
        for (Probe& probe : probes) {
            if (probe.population < 0) continue;
            Cells& cells = *populations[probe.population];
            for (int part = 0; part <= cells.pieces; ++part)
                probe.record.push_back(cells.row(part ? cells.variables() + part - 1 : 0)[probe.cell]);
        }
    }

    // A spike found in step s, with a delay of d, arrives once s + d steps are done.
    void arrive(Wire& wire) {
        std::size_t kept = 0;
        Learning* learning = wire.learning.get();
        reached.clear(); reached_cells.clear();
        for (auto& spike : wire.travelling) {
            const u64 last = wire.start[spike.source + 1];
            const long long age = now - spike.step;
            while (spike.next < last && wire.delay[spike.next] == age) {
                u64 t = wire.target(spike.next), from = 0;
                for (const Landing& land : wire.landings) {
                    if (t < land.end) {
                        Channel& ch = populations[land.population]->channels[land.channel];
                        (ch.alpha ? ch.b : ch.a)[t - from + land.shift] +=
                            wire.sign * ch.kick() * (wire.weight[spike.next] * spike.size);
                        break;
                    }
                    from = land.end;
                }
                if (learning) { reached.push_back(spike.next); reached_cells.push_back(t); }
                ++spike.next;
            }
            // Short-term change keeps a spike for as long as a new delay could still need its size.
            if (spike.next < last || (wire.short_term.on() && age <= wire.most)) wire.travelling[kept++] = spike;
        }
        wire.travelling.resize(kept);
        if (learning) learning->arrived(wire.weight, reached, reached_cells, now);
    }

    // The cells a wire goes to that fired in this step, counted in the wire.
    const std::vector<u64>& fired_targets(const Wire& wire) {
        reached_cells.clear();
        u64 from = 0;
        for (const Landing& land : wire.landings) {
            const auto& all = spikes[land.population];
            const auto& until = spikes_until[land.population];
            for (u64 k = until[now - 1 - kept_from]; k < until[now - kept_from]; ++k)
                if (all[k] >= land.shift && all[k] - land.shift < land.end - from)
                    reached_cells.push_back(all[k] - land.shift + from);
            from = land.end;
        }
        return reached_cells;
    }

    void send(Wire& wire, long long step) {
        for (const Origin& origin : wire.origins) {
            const auto& all = spikes[origin.population];
            const auto& until = spikes_until[origin.population];
            for (u64 k = until[step - 1 - kept_from]; k < until[step - kept_from]; ++k) {
                u64 cell = all[k];
                if (cell < origin.first || cell >= origin.first + origin.count) continue;
                u64 source = cell - origin.first + origin.shift;
                const double size = wire.short_term.on() ? wire.short_term.spike(source, step) : 1;
                if (wire.start[source] < wire.start[source + 1])
                    wire.travelling.push_back({source, step, wire.start[source], size});
            }
        }
    }

    // Works out again which spikes of a wire are on their way, after its delays changed.
    // `reach` was its longest delay. Any older spike had arrived everywhere and stays that way.
    void rebuild_travelling(Wire& wire, u32 reach) {
        if (wire.short_term.on()) {     // sending them again would tire the connections twice
            for (auto& spike : wire.travelling) spike.next = wire.start[spike.source];
        } else {
            wire.travelling.clear();
            const long long back = std::min(reach, wire.longest());
            for (long long s = std::max(kept_from + 1, now - back); s <= now; ++s) send(wire, s);
        }
        std::size_t kept = 0;
        for (auto& spike : wire.travelling) {
            const u64 last = wire.start[spike.source + 1];
            while (spike.next < last && wire.delay[spike.next] < now - spike.step) ++spike.next;
            if (spike.next < last || (wire.short_term.on() && now - spike.step <= wire.most))
                wire.travelling[kept++] = spike;
        }
        wire.travelling.resize(kept);
    }

    // Drops spikes and voltages up to this step, but never any that a changed delay could need.
    // `oldest` is the earliest step the network may still go back to, except for the start.
    void forget(long long until, long long oldest) {
        for (Wire& wire : wires) until = std::min(until, std::min(now, oldest) - (long long)wire.longest() - 1);
        if (until <= kept_from) return;
        for (std::size_t p = 0; p < populations.size(); ++p) {
            auto& counts = spikes_until[p];
            const u64 gone = counts[until - kept_from];
            spikes[p].erase(spikes[p].begin(), spikes[p].begin() + gone);
            counts.erase(counts.begin(), counts.begin() + (until - kept_from));
            for (u64& count : counts) count -= gone;
        }
        for (Probe& probe : probes) {
            if (probe.population < 0 || until <= probe.from) continue;
            const long long width = 1 + populations[probe.population]->pieces;
            probe.record.erase(probe.record.begin(), probe.record.begin() + (until - probe.from) * width);
            probe.from = until;
        }
        kept_from = until;
    }

    void play(Pattern& pattern) {
        const long long round = pattern.number(now);
        if (round < 0) return;
        const Pattern::Round& spikes_now = pattern.at(now);
        const long long step = now - pattern.begin - round * pattern.every;
        for (std::size_t i = 0; i < spikes_now.cell.size(); ++i) {
            if (spikes_now.step[i] != step) continue;
            for (const Pattern::Piece& piece : pattern.pieces)
                if (spikes_now.cell[i] >= piece.shift && spikes_now.cell[i] - piece.shift < piece.count)
                    populations[piece.population]->make_fire(spikes_now.cell[i] - piece.shift);
        }
    }

    void apply(Input& input) {
        Cells& cells = *populations[input.population];
        const double time = double(now - 1);
        for (u64 i = 0; i < input.count; ++i) {
            const u64 c = input.first + i;
            if (input.kind == Input::pulse) {
                if (time != input.begin[i]) continue;
            } else if (time < input.begin[i] || time >= input.end[i]) continue;
            if (input.kind == Input::current) {
                cells.extra[input.part * cells.n + c] += input.size[i] * input.weight[i];
                continue;
            }
            double amount = input.size[i];
            if (input.kind == Input::spikes) {
                int count = 0;
                for (u64 key : input.keys)
                    count += poisson(uniform(key, input.shift + i, u64(now)),
                                     input.size[i] / double(input.keys.size()));
                amount = count;
            }
            Channel& ch = cells.channels[input.channel];
            (ch.alpha ? ch.b : ch.a)[c] += ch.kick() * amount * input.weight[i];
        }
    }

    State save() const {
        State out{now, {}, {}, {}, {}, {}, {}};
        for (auto& cells : populations) {
            out.y.push_back(cells->y);
            out.hold.push_back(cells->hold);
            out.channels.push_back(cells->channels);
            out.raised.push_back(cells->raised);
        }
        for (auto& wire : wires) {
            out.travelling.push_back(wire.travelling);
            out.short_term.push_back(wire.short_term);
        }
        return out;
    }

    // Learned weights are not part of a state, so they stay as they are now.
    void load(const State& state) {
        now = state.step;
        if (now < kept_from) {          // from before everything that is kept, so begin again there
            kept_from = now;
            for (auto& all : spikes) all.clear();
            for (auto& counts : spikes_until) counts.assign(1, 0);
        }
        for (std::size_t p = 0; p < populations.size(); ++p) {
            Cells& cells = *populations[p];
            cells.y = state.y[p];
            cells.hold = state.hold[p];
            cells.channels = state.channels[p];
            if (!cells.raised.empty() && !state.raised[p].empty()) cells.raised = state.raised[p];
            else std::fill(cells.raised.begin(), cells.raised.end(), 0.0);
            cells.made.clear();
            spikes_until[p].resize(now - kept_from + 1);
            spikes[p].resize(spikes_until[p][now - kept_from]);
        }
        for (Probe& probe : probes) {
            if (probe.population < 0) continue;
            if (now < probe.from) { probe.from = now; probe.record.clear(); }
            probe.record.resize((now - probe.from) * (1 + populations[probe.population]->pieces));
        }
        for (std::size_t w = 0; w < wires.size(); ++w) {
            Wire& wire = wires[w];
            const ShortTerm& then = state.short_term[w];
            wire.travelling = state.travelling[w];
            if (wire.short_term.on() && !then.R.empty()) {      // its settings stay as they are now
                wire.short_term.R = then.R; wire.short_term.u = then.u; wire.short_term.seen = then.seen;
            } else if (wire.short_term.on()) wire.short_term.rest();
            if (wire.learning) wire.learning->blank(now);
        }
    }

private:
    std::vector<u64> reached, reached_cells;            // room for one step of one wire
};

}  // namespace col
