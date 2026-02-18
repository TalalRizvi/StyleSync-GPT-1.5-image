# StyleSync repo setup: brand vs demo

- **Brand / production codebase:** [StyleSync-GPT-1.5-image](https://github.com/TalalRizvi/StyleSync-GPT-1.5-image) — code you finalize for brands (Gemini sizing + Replicate mask + OpenAI gpt-image-1.5 try-on).
- **Demo codebase:** [StyleSync-main](https://github.com/TalalRizvi/StyleSync-main) — original repo for demo work; you pull from here when you want to iterate on the demo.

---

## 1. Push this codebase to the brand repo (one-time)

Run these in the **current folder** (StyleSync-main, with the backend/frontend structure you have now).

```bash
# 1. Add the new repo as a remote (call it "brand")
git remote add brand https://github.com/TalalRizvi/StyleSync-GPT-1.5-image.git

# 2. Commit your current work if you have uncommitted changes (new structure, backend, frontend, etc.)
git add -A
git status   # review what will be committed
git commit -m "Brand codebase: Gemini sizing, Replicate mask, OpenAI gpt-image-1.5 try-on"

# 3. Push main to the brand repo (creates main on the new repo)
git push -u brand main
```

After this, the brand repo will have this codebase. Your existing `origin` still points at StyleSync-main (demo).

---

## 2. Working with both repos from now on

**Option A – Keep this folder as the brand codebase**

- This folder: `origin` = StyleSync-main, `brand` = StyleSync-GPT-1.5-image.
- To send updates to the **brand** repo: `git push brand main`.
- To get updates from the **demo** repo: `git fetch origin` then `git merge origin/main` (or `git pull origin main`). Resolve any conflicts if the two codebases diverge.

**Option B – Separate folders (recommended if you want a clean split)**

- **Brand folder:** clone the brand repo and work there for brand/production.
  ```bash
  cd ~/Documents/StyleSync   # or wherever you want
  git clone https://github.com/TalalRizvi/StyleSync-GPT-1.5-image.git StyleSync-brand
  cd StyleSync-brand
  ```
- **Demo folder:** clone the original repo and work there for demo.
  ```bash
  git clone https://github.com/TalalRizvi/StyleSync-main.git StyleSync-demo
  cd StyleSync-demo
  ```
- When you want to bring demo changes into the brand codebase later, you can add StyleSync-main as a remote in the brand repo and merge or cherry-pick:
  ```bash
  cd StyleSync-brand
  git remote add demo https://github.com/TalalRizvi/StyleSync-main.git
  git fetch demo
  git merge demo/main   # or cherry-pick specific commits
  ```

---

## 3. Remotes at a glance

| Remote  | URL                                              | Use                         |
|---------|--------------------------------------------------|-----------------------------|
| `origin`| https://github.com/TalalRizvi/StyleSync-main.git | Demo repo (current default) |
| `brand` | https://github.com/TalalRizvi/StyleSync-GPT-1.5-image.git | Brand/production repo       |

After `git push -u brand main`, your local `main` tracks `brand/main` for push/pull by default when you run `git push` or `git pull` in this branch. To push to brand: `git push brand main`. To pull from demo: `git pull origin main`.
