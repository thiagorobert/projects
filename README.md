# projects

Things I've been building. Source for https://blog.thiago.pub/projects/ (GitHub Pages, served via the
`thiagorobert.github.io` user site's custom domain, like `dreamscapes` and `archery`).

Plain static HTML: one `index.html` with inline CSS, no build step, no external fonts/scripts/trackers.
Preview images live in `assets/` (800×450 webp).

## Cards
- **Dreamscapes**, **Orbits**, **AIrcherlog**, **Darts**: each About page lives next to its app, at
  `blog.thiago.pub/<app>/about/`.
- **Colobot on WASM** (https://thiago.pub/autocolobot/play/) and **Autocolobot** (https://thiago.pub/autocolobot/):
  both apps are on S3/CloudFront, deployed from github.com/thiagorobert/autocolobot, not from here. Their About
  pages live in this repo: `colobot-wasm/index.html` and `autocolobot/index.html`, served at
  https://blog.thiago.pub/projects/colobot-wasm/ and https://blog.thiago.pub/projects/autocolobot/.

## TODO
- Link those two About pages from the autocolobot pages on thiago.pub (a change in the autocolobot repo).
