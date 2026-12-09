# Product Guidelines: Threads Content Core System

## 1. Brand & Content Voice (Generated Output)
- **Authentic Human Tone ("活人感")**: Generated Threads posts and comment replies must read like real people sharing genuine thoughts, stories, or everyday observations—never robotic, overly polished, or overtly promotional.
- **Anti-AI-Smell Discipline**: Avoid generic LLM clichés, repetitive hooks, inflated claims, and unnatural transitions; enforce market-specific forbidden-word and AI-smell lists before human review.
- **Natural Brand Insertion**: Promotional ("PR") content must respect the target ratio (30–40%) and only include brand mentions when the narrative or visual evidence naturally supports them.
- **Fact & Memory Consistency**: Every account's posts must stay consistent with its Persona definition, Life Bible, and historical Post Memory; ungrounded stories must be marked as concept drafts rather than presented as real events.

## 2. Application UI & Prose Tone
- **Clarity & Operational Precision**: UI copy should be direct, action-oriented, and unambiguous—especially around irreversible actions (publishing to Threads, deleting posts, revoking keys/sessions, or deleting organizations).
- **Bilingual Support (`zh-CN` / `en`)**: Maintain first-class Simplified Chinese (`zh-CN`) and English (`en`) labels and descriptions across navigation, status dictionaries, and operational alerts.
- **Safety Visibility**: Always surface environment safety states prominently (e.g., `DRY-RUN` mode badges, four-eyes review requirements, and account token health warnings) so operators never mistake simulated runs for live publishing.

## 3. Visual Design & UX Principles
- **Theme & Semantic Color Tokens**:
  - Support seamless **Light** and **Dark** modes via CSS variables (`globals.css`).
  - **Primary Accent**: Indigo (`#4f46e5` / `hsl(243 75% 59%)`) for primary actions, links, and active states.
  - **Semantic Status Colors**: Success (`--success`), Warning (`--warning`), Danger (`--danger`), Info (`--info`), and `--accent-pr` reserved strictly for identifying **PR posts**.
- **Typography & Readability**:
  - Font stack: `"Inter", "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif`.
  - Body text baseline `14px` (`line-height: 22px`), with no UI text smaller than `12px`.
- **Workflow-Centric Layouts**:
  - Organize navigation by operational flow (**Workspace**, **Content Production**, **Analytics/Data**, **Assets & Rules**, **Settings**).
  - Use side-by-side comparison layouts (e.g., the three-column Review Desk pairing reference cases, formatted post preview, and persona/QC diagnostics) to keep human verification fast and verifiable.
- **Accessibility**: Maintain visible `:focus-visible` outlines, keyboard navigability across dialogs/drawers, and Storybook a11y checks (`@storybook/addon-a11y`).
