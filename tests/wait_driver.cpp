#include <initializer_list>
#include "../runtime/wait.hpp"
#include <cstdio>

int main() {
    unsigned handles[] = {0, 1, 2};
    for (unsigned all : {0u, 1u}) {
        for (unsigned mask = 0; mask < 8; ++mask) {
            unsigned left = mask, result = 258;
            core_try_wait(handles, 3, all, 7,
                [&](unsigned i, unsigned tid) {return tid == 7 && (left & (1u << i));},
                [&](unsigned i, unsigned) {left &= ~(1u << i); return i == 1;},
                result);
            std::printf("%u %u %u %u\n", all, mask, result, left);
        }
    }
}
