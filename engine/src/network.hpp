// The whole network, and one time step of it.
#pragma once
#include "build.hpp"
#include "cells.hpp"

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
    struct Travelling { u64 source; long long step; u64 next; };
    std::vector<Travelling> travelling;

    // -- learning
    int rule = 0; double ap=0, am=0, tp=20, tm=20, wmax=0, soft=0, sub=0, norm=0;
    std::vector<float> x; std::vector<long long> xt;        // trace of each synapse, and when it was right
    std::vector<double> y; std::vector<long long> yt;       // of each target
    std::vector<u64> in_start, in_list;
    void learn(int r, double a, double b, double c, double d, double w, double s, double sb, u64 n_to) {
        rule=r; ap=a; am=b; tp=c; tm=d; wmax=w; soft=s; sub=sb;
        if (!x.empty()) return;
        x.assign(weight.size(),0); xt.assign(weight.size(),0); y.assign(n_to,0); yt.assign(n_to,0);
        in_start.assign(n_to+1,0);
        for (u64 k=0;k<weight.size();++k) ++in_start[target(k)+1];
        std::partial_sum(in_start.begin(),in_start.end(),in_start.begin());
        in_list.resize(weight.size()); auto nx=in_start;
        for (u64 k=0;k<weight.size();++k) in_list[nx[target(k)]++]=k;
    }
    void on_arrival(u64 k, u64 t, long long now, double h) {
        const double post = y[t]*std::exp(-(now-yt[t])*h/tm);
        double w = weight[k];
        w -= am*post*(soft? w : wmax);
        weight[k] = std::min(std::max(w,0.0),wmax);
        x[k] = float(x[k]*std::exp(-(now-xt[k])*h/tp)+1); xt[k]=now;
    }
    void on_spike(u64 t, long long now, double h) {
        for (u64 i=in_start[t];i<in_start[t+1];++i) { u64 k=in_list[i];
            const double pre=x[k]*std::exp(-(now-xt[k])*h/tp);
            double w=weight[k]; w += (ap*pre - sub)*(soft? wmax-w : wmax);
            weight[k]=std::min(std::max(w,0.0),wmax); }
        y[t]=y[t]*std::exp(-(now-yt[t])*h/tm)+1; yt[t]=now;
    }
    u32 most = 0;                       // the longest delay, kept because the lists can be huge
    u32 longest() const { return most; }

    u64 target(u64 k) const { return target64.empty() ? target32[k] : target64[k]; }

    // Each list is let go as soon as it is used, because they can be very large.
    void sort(std::vector<u64> source, std::vector<u64> to, std::vector<double> w,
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
    std::vector<std::vector<Wire::Travelling>> travelling;      // for each wire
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
        for (std::size_t p = 0; p < populations.size(); ++p) {
            populations[p]->advance();
            populations[p]->find_spikes(spikes[p]);
            spikes_until[p].push_back(spikes[p].size());
        }
        for (Wire& wire : wires) if (wire.rule) { u64 from=0;
            for (const Landing& land : wire.landings) {
                const auto& all=spikes[land.population]; const auto& until=spikes_until[land.population];
                for (u64 k=until[now-1-kept_from];k<until[now-kept_from];++k)
                    if (all[k]>=land.shift && all[k]-land.shift<land.end-from) wire.on_spike(all[k]-land.shift+from, now-0, h);
                from=land.end; } }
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
        for (auto& spike : wire.travelling) {
            const u64 last = wire.start[spike.source + 1];
            const long long age = now - spike.step;
            while (spike.next < last && wire.delay[spike.next] == age) {
                u64 t = wire.target(spike.next), from = 0;
                for (const Landing& land : wire.landings) {
                    if (t < land.end) {
                        Channel& ch = populations[land.population]->channels[land.channel];
                        (ch.alpha ? ch.b : ch.a)[t - from + land.shift] +=
                            wire.sign * ch.kick() * wire.weight[spike.next];
                        if (wire.rule) wire.on_arrival(spike.next, t, now, h);
                        break;
                    }
                    from = land.end;
                }
                ++spike.next;
            }
            if (spike.next < last) wire.travelling[kept++] = spike;
        }
        wire.travelling.resize(kept);
    }

    void send(Wire& wire, long long step) {
        for (const Origin& origin : wire.origins) {
            const auto& all = spikes[origin.population];
            const auto& until = spikes_until[origin.population];
            for (u64 k = until[step - 1 - kept_from]; k < until[step - kept_from]; ++k) {
                u64 cell = all[k];
                if (cell < origin.first || cell >= origin.first + origin.count) continue;
                u64 source = cell - origin.first + origin.shift;
                if (wire.start[source] < wire.start[source + 1])
                    wire.travelling.push_back({source, step, wire.start[source]});
            }
        }
    }

    // Works out again which spikes of a wire are on their way, after its delays changed.
    // `reach` was its longest delay. Any older spike had arrived everywhere and stays that way.
    void rebuild_travelling(Wire& wire, u32 reach) {
        wire.travelling.clear();
        const long long back = std::min(reach, wire.longest());
        for (long long s = std::max(kept_from + 1, now - back); s <= now; ++s) send(wire, s);
        std::size_t kept = 0;
        for (auto& spike : wire.travelling) {
            const u64 last = wire.start[spike.source + 1];
            while (spike.next < last && wire.delay[spike.next] < now - spike.step) ++spike.next;
            if (spike.next < last) wire.travelling[kept++] = spike;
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
        State out{now, {}, {}, {}, {}};
        for (auto& cells : populations) {
            out.y.push_back(cells->y);
            out.hold.push_back(cells->hold);
            out.channels.push_back(cells->channels);
        }
        for (auto& wire : wires) out.travelling.push_back(wire.travelling);
        return out;
    }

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
            cells.made.clear();
            spikes_until[p].resize(now - kept_from + 1);
            spikes[p].resize(spikes_until[p][now - kept_from]);
        }
        for (Probe& probe : probes) {
            if (probe.population < 0) continue;
            if (now < probe.from) { probe.from = now; probe.record.clear(); }
            probe.record.resize((now - probe.from) * (1 + populations[probe.population]->pieces));
        }
        for (std::size_t w = 0; w < wires.size(); ++w) wires[w].travelling = state.travelling[w];
    }
};

}  // namespace col
