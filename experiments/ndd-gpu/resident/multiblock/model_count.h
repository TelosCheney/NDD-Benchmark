#pragma once

#ifdef __CUDACC__
#define COUNT_INLINE __host__ __device__ inline
#else
#define COUNT_INLINE inline
#endif

// A 256-bit count covers the complete domain of the expanded resident
// workloads, with arithmetic modulo 2^256 until the final projection.
struct ModelCount {
    unsigned long long words[4]{};

    COUNT_INLINE ModelCount plus(const ModelCount& rhs) const {
        ModelCount result;
        unsigned carry=0;
        for (unsigned i=0;i<4;++i) {
            auto sum=words[i]+rhs.words[i];
            result.words[i]=sum+carry;
            carry=(sum<words[i]) || (result.words[i]<sum);
        }
        return result;
    }

    COUNT_INLINE ModelCount shift(unsigned bits) const {
        ModelCount result;
        unsigned whole=bits/64, rest=bits%64;
        for (unsigned i=whole;i<4;++i) {
            result.words[i]=words[i-whole]<<rest;
            if (rest && i>whole) result.words[i]|=words[i-whole-1]>>(64-rest);
        }
        return result;
    }

    COUNT_INLINE ModelCount down(unsigned bits) const {
        ModelCount result;
        unsigned whole=bits/64, rest=bits%64;
        for (unsigned i=0;i+whole<4;++i) {
            result.words[i]=words[i+whole]>>rest;
            if (rest && i+whole+1<4) result.words[i]|=words[i+whole+1]<<(64-rest);
        }
        return result;
    }

    COUNT_INLINE ModelCount times(unsigned factor) const {
        if (factor==1) return *this;
        ModelCount result;
        unsigned long long carry=0;
        for (unsigned i=0;i<4;++i) {
            auto low=(words[i]&0xffffffffULL)*factor+carry;
            auto high=(words[i]>>32)*factor+(low>>32);
            result.words[i]=(high<<32)|(low&0xffffffffULL);
            carry=high>>32;
        }
        return result;
    }
};

#undef COUNT_INLINE

#ifndef __CUDACC__
#include <algorithm>
#include <string>

static unsigned divide_count(ModelCount& count, unsigned divisor)
{
    unsigned __int128 remainder=0;
    for (unsigned i=4;i--;) {
        auto numerator=(remainder<<64)|count.words[i];
        count.words[i]=numerator/divisor;
        remainder=numerator%divisor;
    }
    return remainder;
}

static std::string count_decimal(ModelCount count)
{
    std::string result;
    do {
        result.push_back('0'+divide_count(count,10));
    } while (count.words[0]||count.words[1]||count.words[2]||count.words[3]);
    std::reverse(result.begin(),result.end());
    return result;
}
#endif
