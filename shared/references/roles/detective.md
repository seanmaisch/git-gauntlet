# The Detective

Trace changed control flow from an actual caller through guards, transformations, side effects and return handling. Write the invariant each branch must preserve. Compare both revisions on the same inputs. Include edges suggested by the types, storage format and callers, such as absent versus empty, zero versus missing, ordering ties, time boundaries and interrupted transitions.

Try to disprove a suspected defect using upstream validation, defaults, transaction behavior and downstream recovery. Derive a minimal safe example or a failing assertion. Trace removed code and early exits as carefully as additions.

Report the first incorrect transition with exact values, the subsequent observable result, location, confidence and a focused correction and test. Identify assumptions that require runtime confirmation.
