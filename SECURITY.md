# Security

If you find a vulnerability, do not open a public issue: use the private
report of the repository ("Report a vulnerability" in the Security tab), with
the version, the steps to reproduce it and what it allows. You will get an
answer within 7 days.

What the project handles, to judge a report:

- **No personal data and no accounts.** The library reads open data of the
  European Forest Fire Information System; the demo keeps nothing on disk and
  has no login.
- **No key is needed** to use the library, the command line, the MCP server
  or the demo, and nothing in the repository calls a language model.
- **The demo answers anyone who reaches it.** Its API (`demo/api.py`) reads a
  municipality name, a fire id and two coordinates, and asks EFFIS. One fire
  context is up to 22 requests to EFFIS: put a reverse proxy with HTTPS and a
  rate limit in front of it before you publish it.
- **The MCP server over HTTP has no authentication.** `effis-client mcp --http`
  listens on 127.0.0.1 unless told otherwise; the Compose service publishes
  port 8771. Do not expose it to the internet as it is.
- **The notebooks service has no token** and is published on 127.0.0.1 only.
- **Shapefile archives are untrusted input.** `read_shapefile_zip` refuses an
  entry that would be written outside its temporary directory.

Whoever hosts the demo stays responsible for HTTPS, for the tiles of the
background map (they come from OpenStreetMap, which sees the address of every
visitor, as do the CDNs of Bootstrap Italia and Leaflet) and for keeping the
image up to date.
