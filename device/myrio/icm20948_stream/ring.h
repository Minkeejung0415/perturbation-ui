#pragma once
// Single-producer / single-consumer lock-free ring. The acquisition thread
// pushes and never blocks; a full ring rejects the record (caller counts it).
#include <atomic>
#include <cstddef>
#include <vector>

template <class T>
class Ring {
    std::vector<T> slots;
    size_t mask;
    std::atomic<size_t> head{0}, tail{0}; // head: next write, tail: next read
public:
    explicit Ring(size_t capacityPow2) : slots(capacityPow2), mask(capacityPow2 - 1) {}
    bool push(const T& v) {
        const size_t h = head.load(std::memory_order_relaxed);
        if (h - tail.load(std::memory_order_acquire) >= slots.size()) return false;
        slots[h & mask] = v;
        head.store(h + 1, std::memory_order_release);
        return true;
    }
    size_t pop(T* out, size_t max) {
        const size_t t = tail.load(std::memory_order_relaxed);
        size_t n = head.load(std::memory_order_acquire) - t;
        if (n > max) n = max;
        for (size_t i = 0; i < n; ++i) out[i] = slots[(t + i) & mask];
        tail.store(t + n, std::memory_order_release);
        return n;
    }
    size_t size() const { return head.load(std::memory_order_acquire) - tail.load(std::memory_order_acquire); }
    size_t capacity() const { return slots.size(); }
};
