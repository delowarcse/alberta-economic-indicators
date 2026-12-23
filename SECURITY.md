# Security policy

## Supported versions

Security fixes are made for the latest released version.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private vulnerability reporting instead: on the repository page, open the **Security** tab and choose **Report a vulnerability**. You should receive a reply within seven days.

Problems that matter most here:

- code execution or path traversal through a config file or a CSV path in it;
- script or HTML injection through series names, units or descriptions into the dashboard or the briefing note;
- the dashboard reachable beyond the computer without the user asking for it;
- any network call other than `econ fetch` and `econ lookup` (Statistics Canada WDS and the EIA file).

## Data

This project uses only public data: Statistics Canada tables under the Statistics Canada Open Licence and U.S. Energy Information Administration data in the public domain. It holds no personal information. If you find anything that looks like personal or confidential information, report it privately as above so it can be removed from the history.
