# projects

The source of **https://thiago.pub/**: a short About, the résumé link, and the things I've been building.

Plain static HTML: inline CSS, no build step, no external fonts/scripts/trackers. The tree mirrors the site:

| Repo                               | thiago.pub                                     |
| ---------------------------------- | ---------------------------------------------- |
| `index.html`                       | https://thiago.pub/                            |
| `projects/assets/*.webp`           | https://thiago.pub/projects/assets/… (800×450) |
| `projects/colobot-wasm/index.html` | https://thiago.pub/projects/colobot-wasm/      |
| `projects/autocolobot/index.html`  | https://thiago.pub/projects/autocolobot/       |

Links between these files are relative (`projects/…`, `../../`, `../autocolobot/`), so the tree previews as is:
`python3 -m http.server -d . 8000`, then http://localhost:8000/. Check every link with
`python3 scripts/check_links.py` (add `--external` to also fetch the outside ones).

## Cards
- **Dreamscapes**, **Orbits**, **AIrcherlog**, **Darts**: each About page lives next to its app, at
  `blog.thiago.pub/<app>/about/`.
- **Colobot on WASM** (https://thiago.pub/autocolobot/play/) and **Autocolobot** (https://thiago.pub/autocolobot/):
  both apps are deployed from github.com/thiagorobert/autocolobot, not from here. Their About pages live here,
  under `projects/`: the apps own `thiago.pub/autocolobot/`, so the About pages can't sit at the root.

## Publishing
`.github/workflows/deploy.yml` publishes every push to main (or a manual run on main):

1. **check**: `scripts/check_links.py` checks every internal link and asset; `scripts/redirects.py` generates
   the redirect stubs from the tree, and they're checked too.
2. **s3**: uploads `index.html` to `s3://thiago.pub/index.html` and `projects/` to `s3://thiago.pub/projects/`
   (HTML: `text/html; charset=utf-8`, `max-age=300`; images: `max-age=86400`), deletes what's no longer in the
   repo under `projects/` only, then invalidates `/`, `/index.html` and `/projects/*` on CloudFront
   (EJLT6FMDLT5) and waits for it. AWS access is OIDC, with the role in the repo variable
   `AWS_DEPLOY_ROLE_ARN`; if it's unset, nothing is published and the run says so in a notice.
3. **pages**: once thiago.pub has the pages, deploys the stubs to GitHub Pages, so the old URLs redirect:

   | Old (blog.thiago.pub)          | New                                        |
   | ------------------------------ | ------------------------------------------ |
   | `/projects/`                   | https://thiago.pub/                        |
   | `/projects/colobot-wasm/`      | https://thiago.pub/projects/colobot-wasm/  |
   | `/projects/autocolobot/`       | https://thiago.pub/projects/autocolobot/   |
   | `/projects/assets/<file>`      | https://thiago.pub/projects/assets/<file> (opened in a browser; via `404.html`) |
   | anything else under `/projects/` | https://thiago.pub/ (via `404.html`)     |

   Each stub has `location.replace()` (keeps the query and `#hash`), a meta refresh for clients without
   JavaScript, `rel=canonical` and `noindex`. Nothing else is published there: the site lives in one place.

This repo owns exactly two things in the bucket: the key `index.html` and the prefix `projects/`. Everything
else there (the résumé, `autocolobot/`, PDFs, images) belongs to something else and is never touched.

`.github/workflows/ci.yml` runs the same checks on pull requests, plus actionlint.

Roll back: revert the commit on main; the deploy publishes the reverted tree.

## One-time setup
Done once, by someone with AWS and repo admin access; nothing here does it.

1. **GitHub OIDC provider** in AWS account 438075176236: `token.actions.githubusercontent.com`, audience
   `sts.amazonaws.com`. One per account; create it only if it isn't there yet:
   ```sh
   aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com
   ```
2. **IAM role** (e.g. `projects-deploy`) with this trust policy. The repo was created after 15 July 2026, so its
   OIDC tokens carry GitHub's immutable `sub` claim, with the owner and repo IDs
   (`gh api repos/thiagorobert/projects/actions/oidc/customization/sub` shows the prefix). The deploy job uses
   no GitHub environment, so only `main` matches:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": {
           "Federated": "arn:aws:iam::438075176236:oidc-provider/token.actions.githubusercontent.com"
         },
         "Action": "sts:AssumeRoleWithWebIdentity",
         "Condition": {
           "StringEquals": {
             "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
             "token.actions.githubusercontent.com:sub": "repo:thiagorobert@311255/projects@1490411858:ref:refs/heads/main"
           }
         }
       }
     ]
   }
   ```
   and this permissions policy (exactly the calls the workflow makes: PutObject, ListObjectsV2 on `projects/`,
   DeleteObject under `projects/`, CreateInvalidation and GetInvalidation):
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Sid": "UploadTheSite",
         "Effect": "Allow",
         "Action": "s3:PutObject",
         "Resource": [
           "arn:aws:s3:::thiago.pub/index.html",
           "arn:aws:s3:::thiago.pub/projects/*"
         ]
       },
       {
         "Sid": "DeleteOnlyUnderProjects",
         "Effect": "Allow",
         "Action": "s3:DeleteObject",
         "Resource": "arn:aws:s3:::thiago.pub/projects/*"
       },
       {
         "Sid": "ListOnlyProjects",
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::thiago.pub",
         "Condition": {
           "StringLike": {
             "s3:prefix": "projects/*"
           }
         }
       },
       {
         "Sid": "InvalidateCloudFront",
         "Effect": "Allow",
         "Action": [
           "cloudfront:CreateInvalidation",
           "cloudfront:GetInvalidation"
         ],
         "Resource": "arn:aws:cloudfront::438075176236:distribution/EJLT6FMDLT5"
       }
     ]
   }
   ```
3. **Repo variable** `AWS_DEPLOY_ROLE_ARN` (Settings → Secrets and variables → Actions → Variables) = the
   role's ARN.
4. **Bucket**: the S3 website's index document must be `index.html`, so `thiago.pub/` serves this page and
   `thiago.pub/projects/<page>/` serves its `index.html`. If the CloudFront distribution has a default root
   object, it must be `index.html` too (or unset).
5. **GitHub Pages** source: Settings → Pages → Build and deployment → Source: **GitHub Actions** (it used to
   deploy from the main branch). The `pages` job deploys through the `github-pages` environment.
