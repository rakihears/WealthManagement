# Local-First Development & Git/Vercel Deployment Freeze Rule

1. **Local Development & Verification First**: All bug fixes, features, UI/UX updates, and tests must be developed, verified, and frozen locally (`127.0.0.1:8010` / `127.0.0.1:8011`) first.
2. **No Unprompted GitHub Push**: Do **NOT** run `git push` to GitHub without explicit user confirmation after reviewing/discussing the local freeze.
3. **No Unprompted Vercel Deploy**: Do **NOT** run `vercel --prod` or deploy to Vercel without explicit user confirmation after local verification and discussion.
