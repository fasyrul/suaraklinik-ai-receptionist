# App organization rules

Keep the app easy for a beginner to read and navigate.

- Put screens and page-specific UI in `pages/`.
- Put shared, reusable UI pieces in `components/`.
- Put saving, loading, database access, and persistence in `data/`.
- Give each file one clear responsibility and a descriptive name.
- Keep every maintained source file at or below 300 lines. Split large files by responsibility; do not compress code to meet the limit.
- Before adding a file, function, component, or dependency, search the existing app for something that already does the job. Reuse or extend it where appropriate.
- Keep entry points small and easy to follow.
- Preserve the app's existing behavior during organization work, including routes, API responses, voice flows, appointment confirmation, and stored data.
- Create a local Git save point before refactoring. Check for secrets, generated files, virtual environments, downloaded models, and runtime data before staging files. Do not commit those items.
- Clean up one folder at a time. Update its references and run the relevant existing checks before continuing to another folder.
- Prefer straightforward imports and explicit functions. Avoid unnecessary abstractions and duplicate implementations.
- Use existing tests to verify behavior and report any checks that could not run.
- Do not delete existing user data or unrelated work.

# Where to start

Run `START_RECEPTIONIST.cmd` from this folder. Start reading at `app.py`. Browser files live in `static/pages/` and `static/components/`. Database connections and retrieval index access live in `data/`.
