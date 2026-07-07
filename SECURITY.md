# Security Policy

SecondBrain is designed for private memory workflows. Treat the MCP endpoint and learner environment as sensitive infrastructure.

## Do Not Commit

- MCP bearer tokens
- Model provider API keys
- Passwords, cookies, SSH keys, private keys
- Production `.env` files
- Raw conversation logs
- Memory database files or generated reports containing private user data

## Recommended Practices

- Use `SECONDBRAIN_MCP_TOKEN` or `MCP_BEARER_TOKEN` from environment variables.
- Keep production endpoints and credentials outside git.
- Use user-approved summaries instead of full conversation transcripts.
- Re-verify live server state before trusting remembered deployment facts.
- Rotate any credential that was accidentally pasted into a prompt, log, screenshot, or repository.

## Reporting

For a personal deployment, rotate affected credentials first, then file a private issue or contact the repository owner out of band.

