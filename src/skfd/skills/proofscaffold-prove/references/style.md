# Check proof sources before verification

Run these commands from a trusted checkout or use a project path. A directory with a Metamath entry selects exactly its include closure. Other projects select the sources under src if present. A bare installed unit name selects a read-only copy.

```sh
skfd lint . --json
skfd format --check .
skfd format --diff --width 88 package.mm
skfd format --width 88 draft.mm
skfd lint identity.py --require setmm
```

Lint reads code without importing the Python builder. It checks include paths, scope, duplicate and inactive labels, proof holes, compressed proof syntax and the payload pins of direct Metamath dependencies. The Python checks include compilation and literal `ctx.deps["unit"]` lookups against explicit imports. Computed keys, Python exports and full proof semantics require a build. An unknown proof reference can be checked statically only when all providers are native Metamath sources.

Format defaults to writing source files after preparing the whole change. Use `--check` for CI or `--diff` for review. Either preview returns a nonzero status for differences. Both commands support `--json` for diagnostics. The Metamath formatter normalizes whitespace, retaining line breaks, indentation and aligned statements. An explicit `--width` requests token-based wrapping, with long tokens and comments kept intact. Formatting Python requires Ruff, available in the `style` extra. Its output must preserve the Python syntax tree.

Keep historical artifacts, installation directories and hashed source inputs unchanged. Format a copy when a checksum or line number is part of the evidence. Review changes before updating any pins. Reinstall a changed source into a fresh proof path, then run `skfd verify` on the linked package and its consumers. Lint and format do not issue a proof verdict.
