# RomM with public share links

An unofficial fork of [RomM](https://github.com/rommapp/romm). It is RomM's newest stable release plus one feature, **public share links**. Everything else is the work of the RomM team, and [their documentation](https://docs.romm.app) applies here too. Please report problems with share links here, not to them.

## Share a game

Open a game and press the link button, or choose **Share public link** in its ⋯ menu. The link is created and copied right away. Whoever opens it downloads the game, without an account.

- A link never expires by default. Next to **Create link** you can choose 1, 7 or 30 days instead.
- **Manage share links**, in the same menu, lists your links to a game and revokes them. A revoked link stops working immediately.
- A link opens that one game and nothing else, and only while the person who created it can still download the game themselves.
- Every user who can sign in can share the games they can see. The audit log records who created and revoked each link.

## Install it

Build the image from a tag, such as `5.5.2-share.1` for RomM 5.5.2:

```bash
git clone --depth 1 --branch 5.5.2-share.1 https://github.com/Doonut/romm.git
cd romm
docker build -f docker/Dockerfile --target frontend-build -t romm-frontend .
docker build -f fork/Dockerfile --target image -t romm-share-links:5.5.2 \
  --build-arg ROMM_VERSION=5.5.2 \
  --build-context frontend=docker-image://romm-frontend .
```

Then use `romm-share-links:5.5.2` in place of `rommapp/romm:5.5.2`. It takes the same settings and works with the same database, and you can go back to the official image at any time. Set `ROMM_BASE_URL` to the address other people reach your server at, so that links are right wherever you create them.

## How it stays current

A daily job looks for a new RomM release. It puts our commits on top of it, builds the image, and runs the tests in [`fork/Dockerfile`](../fork/Dockerfile). Only if they all pass does it update this branch and add a tag.

- `share-links`, this branch, always holds the newest version. It is rebased for every release, so follow the tags if you need history that doesn't change.
- `5.5.2-share.1` is our first version of RomM 5.5.2. A change of ours to the same release becomes `5.5.2-share.2`.
- Don't use GitHub's **Sync fork** button. It mixes RomM's unreleased code into this branch, and the job stops until that is undone.

## Change it

Our code is in `backend/share_links`, `backend/models/share_link.py`, `frontend/src/share-links` and `fork`. RomM's own files only get the few lines that call it. Please keep it that way, because each of those lines can conflict with a new release.

RomM's own tests pass as well, except for `test_every_api_route_requires_auth_or_is_listed_public`. It has a fixed list of the routes that are open to the public, and ours isn't on it, so `backend/tests/share_links` checks that route instead.

Like RomM, this fork is licensed under the [AGPL-3.0](../LICENSE).
