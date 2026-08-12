# ITO — Product Design System

> OpenDesign system for the consumer loyalty application. The product turns purchases into connections and connections into useful rewards.

## 1. Brand

- Promise: **Recompensas que conectam.**
- Attributes: human, simple, trustworthy, contemporary, organized, welcoming.
- Core motif: filled origin point → thin connecting thread → outlined reward circle.
- The product must feel like a useful loyalty service, never an investment, bank, exchange, or crypto wallet.
- Use the ITO wordmark as a composed mark; do not treat it as plain typed text.

## 2. Color

- Canvas / off-white: `#F7F4EF` — 55–70% of the interface.
- Ink: `#1F1F1F` — titles, high-priority text, dark surfaces.
- ITO red: `#E53935` — primary action, active state, progress, reward moments; keep to 5–10%.
- Light beige: `#E8DAD6` — secondary surfaces and quiet information.
- Warm gray: `#6B6763` — supporting text, icons, dividers, disabled state.
- Surface: `#FFFDF9`; line: `#E5DFD8`; success: `#287A45`.
- Red is an energy point, not a page background. Never rely on color alone for status.

## 3. Typography

- Primary family: `Manrope`, then `Avenir Next`, `Segoe UI`, sans-serif.
- Display: Manrope Bold, short, compact, high-contrast; 28–30px in mobile screen headers.
- Section heading: Manrope Bold, 17–20px.
- Body: Manrope Regular, 13–15px, 1.45–1.55 line-height.
- Controls: Manrope Medium or Bold, 11–14px.
- Numerics use tabular figures. Metadata uses warm gray, never low-opacity black.

## 4. Spacing

- Base spacing unit: 4px; primary rhythm: 8px.
- Mobile horizontal padding: 20px; compact devices: 16px.
- Section gap: 28–32px; related-element gaps: 8–14px.
- Minimum interactive target: 44×44px.
- Preserve generous negative space. Avoid dense dashboards and nested-card layouts.

## 5. Layout

- Consumer product is mobile-first and optimized for 320–480px viewports.
- First viewport answers: current points, next reward, and what to do now.
- Persistent bottom navigation has five destinations: Início, Atividade, Lojas, Recompensas, Conta.
- Registering a purchase is the primary action on Home and opens a focused sheet.
- Desktop displays the same authentic mobile application centered on a quiet stage; it does not become a desktop dashboard.

## 6. Components

- Cards: surface or off-white, 12–20px radius, 1px warm border, little or no shadow.
- Primary button: ITO red, white label, 13–14px radius, one dominant action per screen.
- Secondary button: transparent or off-white, warm border, ink text.
- Icons: rounded monoline, consistent stroke, always labelled when meaning is not obvious.
- Progress: thin thread with an origin/destination cue; pair with exact point copy.
- Chips: quiet bordered filters; selected state may use ink or red, never excessive pill decoration.
- Status: icon + plain-language label. Errors explain what happened and what to do next.

## 7. Motion

- Button and selection feedback: 100–150ms.
- Sheets and entering UI: 200–300ms with `cubic-bezier(.2, 0, 0, 1)`.
- Animate navigation, progress, and state change only. No decorative looping animation.
- Reward feedback is one-shot and under 800ms.
- All translation, scale, and rotation respect `prefers-reduced-motion`.

## 8. Voice and State Coverage

- Portuguese (Brazil), warm and direct. Buttons use verbs.
- Use concrete copy: “Faltam 90 pontos para um café grátis.”
- Every data surface covers loading, populated, empty, error, and edge states.
- Empty states contain a helpful headline, explanation, and next action.
- Errors preserve user input and provide recovery. Do not expose technical codes.
- Transactions show establishment, date, points, and human-readable status.

## 9. Anti-patterns

- No crypto, investment, asset, yield, token, chain, or market language in consumer UI.
- No gradients as decoration, glassmorphism, blobs, neon, heavy shadows, or oversized marketing heroes.
- No red-dominated compositions, excessive badges, public rankings, or casino-like gamification.
- No tiny controls, icon-only ambiguity, blank states, infinite spinners, or color-only status.
- Do not place the brand thread behind long copy or repeat it in every card.
