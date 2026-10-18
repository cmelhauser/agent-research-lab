"""Process exit codes shared by every `lab` command (see lab/cli.py)."""

EXIT_OK = 0  # done, passed, confirmed, or a benign wait (nothing to do yet)
EXIT_NOT_PASSED = 1  # ran, but did not pass, was not confirmed, or could not decide
EXIT_ERROR = 2  # a LabError: bad input, missing data, a refused action
