# Public Release Checklist

Use this checklist before pushing SecondBrain to a public GitHub repository.

- [ ] `git status -sb` shows only intended files.
- [ ] No real tokens, passwords, API keys, cookies, private keys, or SSH credentials are present.
- [ ] Production `.env` files are ignored and not tracked.
- [ ] Private deployment domains/IPs are replaced with placeholders or documented as examples.
- [ ] Generated learning data, reports, review files, and caches are ignored.
- [ ] Python tests pass: `python -m unittest discover -v`.
- [ ] MCP wrapper tests pass: `node --test mcp-wrapper/server.test.js`.
- [ ] A license has been chosen before publishing as open source.
- [ ] GitHub remote is set intentionally.

