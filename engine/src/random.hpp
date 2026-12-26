// Random numbers worked out from their place, so nothing has to be remembered.
// Only + - * / and sqrt are used for the Gaussian, so Windows and Linux agree exactly.
#pragma once
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace col {

using u64 = std::uint64_t;
using u32 = std::uint32_t;

// Philox4x32 with 10 rounds (Salmon and others, 2011).
inline std::array<u32, 4> philox(std::array<u32, 4> c, u32 k0, u32 k1) {
    for (int round = 0; round < 10; ++round) {
        u64 a = u64(0xD2511F53u) * c[0], b = u64(0xCD9E8D57u) * c[2];
        c = {u32(b >> 32) ^ c[1] ^ k0, u32(b), u32(a >> 32) ^ c[3] ^ k1, u32(a)};
        k0 += 0x9E3779B9u;
        k1 += 0xBB67AE85u;
    }
    return c;
}

inline double to_unit(u32 low, u32 high) {
    return (double((u64(low) | u64(high) << 32) >> 11) + 0.5) * 0x1p-53;
}

struct Pair { double first, second; };

inline Pair uniforms(u64 key, u64 i, u64 t = 0) {
    auto out = philox({u32(i), u32(i >> 32), u32(t), u32(t >> 32)}, u32(key), u32(key >> 32));
    return {to_unit(out[0], out[1]), to_unit(out[2], out[3])};
}

inline double uniform(u64 key, u64 i, u64 t = 0) { return uniforms(key, i, t).first; }

// 2 * atanh(s), for small s.
inline double twice_atanh(double s) {
    double z = s * s, sum = 0;
    for (int k = 27; k >= 1; k -= 2) sum = sum * z + 1.0 / k;
    return 2 * s * sum;
}

inline double natural_log(double x) {
    u64 bits;
    std::memcpy(&bits, &x, 8);
    int power = int(bits >> 52) - 1023;
    bits = (bits & 0xFFFFFFFFFFFFFull) | 0x3FF0000000000000ull;
    std::memcpy(&x, &bits, 8);
    if (x > 1.4142135623730951) { x *= 0.5; ++power; }
    return power * 6.93147180369123816490e-01 +
           (power * 1.90821492927058770002e-10 + twice_atanh((x - 1) / (x + 1)));
}

inline double log_one_minus(double p) {
    return p < 0.25 ? twice_atanh(-p / (2 - p)) : natural_log(1 - p);
}

template <std::size_t N>
double polynomial(const double (&c)[N], double x) {
    double sum = 0;
    for (std::size_t k = N; k-- > 0;) sum = sum * x + c[k];
    return sum;
}

// The inverse normal curve: Wichura's algorithm AS241, PPND16.
inline double gaussian(double u) {
    static const double
        a[] = {3.3871328727963666080e0, 1.3314166789178437745e2, 1.9715909503065514427e3,
               1.3731693765509461125e4, 4.5921953931549871457e4, 6.7265770927008700853e4,
               3.3430575583588128105e4, 2.5090809287301226727e3},
        b[] = {1.0, 4.2313330701600911252e1, 6.8718700749205790830e2, 5.3941960214247511077e3,
               2.1213794301586595867e4, 3.9307895800092710610e4, 2.8729085735721942674e4,
               5.2264952788528545610e3},
        c[] = {1.42343711074968357734e0, 4.63033784615654529590e0, 5.76949722146069140550e0,
               3.64784832476320460504e0, 1.27045825245236838258e0, 2.41780725177450611770e-1,
               2.27238449892691845833e-2, 7.74545014278341407640e-4},
        d[] = {1.0, 2.05319162663775882187e0, 1.67638483018380384940e0, 6.89767334985100004550e-1,
               1.48103976427480074590e-1, 1.51986665636164571966e-2, 5.47593808499534494600e-4,
               1.05075007164441684324e-9},
        e[] = {6.65790464350110377720e0, 5.46378491116411436990e0, 1.78482653991729133580e0,
               2.96560571828504891230e-1, 2.65321895265761230930e-2, 1.24266094738807843860e-3,
               2.71155556874348757815e-5, 2.01033439929228813265e-7},
        f[] = {1.0, 5.99832206555887937690e-1, 1.36929880922735805310e-1, 1.48753612908506148525e-2,
               7.86869131145613259100e-4, 1.84631831751005468180e-5, 1.42151175831644588870e-7,
               2.04426310338993978564e-15};
    double q = u - 0.5;
    if (std::fabs(q) <= 0.425) {
        double r = 0.180625 - q * q;
        return q * polynomial(a, r) / polynomial(b, r);
    }
    double r = std::sqrt(-natural_log(q < 0 ? u : 1 - u)), x;
    if (r <= 5) x = polynomial(c, r - 1.6) / polynomial(d, r - 1.6);
    else x = polynomial(e, r - 5) / polynomial(f, r - 5);
    return q < 0 ? -x : x;
}

// A setting that is one number, or a Gaussian drawn again until it is allowed.
struct Spread {
    double mean = 0, sd = 0, low = -INFINITY, high = INFINITY;
    bool above = false;                 // low itself is not allowed

    double draw(u64 key, u64 i) const {
        if (sd == 0) return mean;
        for (u64 t = 0;; ++t) {
            double x = mean + sd * gaussian(uniform(key, i, t));
            if (x <= high && (above ? x > low : x >= low)) return x;
        }
    }
};

// How many spikes, from one uniform number. Means above 500 are split by the caller.
inline int poisson(double u, double mean) {
    double chance = std::exp(-mean), total = chance;
    int count = 0;
    while (u > total && count < 5000) {
        chance *= mean / ++count;
        total += chance;
    }
    return count;
}

}  // namespace col
