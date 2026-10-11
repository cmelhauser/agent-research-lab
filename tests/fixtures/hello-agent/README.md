Frozen copy of the original, deliberately incomplete `hello-agent` (accuracy 0.6).

The lab's tests copy this package, not the live `agents/hello-agent`, so training the live agent can't change test expectations. Builders can't read `tests/`, so these hidden eval cases stay hidden.
