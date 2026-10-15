## Round 1
- Hypothesis: baseline returns source unchanged; a general single-edit AST mutation search closes most of the gap.
- Change: tools/repair.py enumerates single-edit mutants (comparison/arith/bool ops, min/max, int/float/bool constants, +1/-1, unary minus add/remove, operand swap, wrong variable), runs each under a SIGALRM limit, keeps those matching all examples, picks lowest cost; ties broken by fewer crashes on perturbed probe inputs. Already-correct programs are returned unchanged.
- Checked: dev/check_repairs.py all ok (added range_sum, clamp_flag, has_neg practice programs); pylint 10/10. ruff not run (tool call denied).
