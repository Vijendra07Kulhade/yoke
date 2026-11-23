# Repository explainer

Use this workflow when explicitly selected to explain the workspace repository.

1. Use the available `list_files` tool for `.` to identify the repository files.
2. Use `read_file` to read `README.md` and the relevant source files from that
   listing. For the Atlas sample, inspect `hello.py`. Read source as text.
3. Base the explanation on those tool results. If a required tool is unavailable
   or a read is denied, state which evidence is missing and keep claims limited
   to evidence already available.
4. Present four short sections: Purpose, Files, Execution boundary, and Evidence.
   In Files, connect each inspected file to its responsibility. In Execution
   boundary, explain whether code was inspected or run. In Evidence, cite the
   workspace-relative files read and identify any remaining uncertainty.

This workflow supplies guidance only. Existing tool registration and workspace
policy determine which operations are available and permitted.
