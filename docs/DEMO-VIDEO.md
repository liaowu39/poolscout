# Record the submission demo

The [track listing](https://superteam.fun/earn/listing/long-tail-ai-agents-with-coingecko-data/) asks for a demo video of **up to three minutes**, viewable by anyone with the link (YouTube, Loom, or X). This is a recording script; no video has been uploaded. The CLI repository also serves as the project demo link for a project without a UI.

| Time | What to show |
| --- | --- |
| 0:00–0:20 | Explain the problem: deciding which newly indexed Solana pools deserve a closer look. Call out read-only research and deterministic scoring. |
| 0:20–1:05 | Run `python -m poolscout scout --demo`. Show Comet's market evidence and RPC freeze signal, Hush's missing evidence, and Orbit's clean pass. Say that demo data is synthetic and reproducible. |
| 1:05–1:55 | Run `python -m poolscout report FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ --demo`. Show the price range, its linked evidence, the holder concentration and a category peer. Explain the live CoinGecko endpoint and Solana RPC roles. |
| 1:55–2:30 | Run `python -m poolscout brief --demo`. Show today's UTC launch count alongside the separate pass/flag totals for the full scan. |
| 2:30–2:45 | Show the README's setup and screenshots, linked data attribution, and `python -m unittest discover -s tests -v`. |

Before submitting: publish the public GitHub repository, upload the recording, test that the video link opens while signed out, then include both links in the submission. Record in offline mode to avoid exposing credentials or unrelated terminal history.
