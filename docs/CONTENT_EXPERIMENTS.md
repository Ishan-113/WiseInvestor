# AiNexTech: evidence-first content experiments

Owner: MayankGupta2310. Planning only; no posts, account access grants or paid campaign authorized by this document.

## Observation (25 December 2026)

[Aiden Johnston, day 148](https://www.instagram.com/p/DhPqtGKTVFV/) was accessible in the Instagram player. The audio was unavailable for inspection and the post caption was only “day 148.” Sampled visible graphics at approximately 23, 32, 52, 72 and 82 seconds show the creator comparing mature reels, educational content, evidence from his own work, and follower conversion. The creator displayed 52 mature vlog reels with median 5,485 views and zero over 100,000; a comparison of proof vs no proof showed 23,522 vs 8,529 median views (2.76x). His AI breakdown showed 405,409 views and 3,544 follows (~8.74 follows/1,000 views); a broadly viral dating joke showed 478,836 views and 133 follows (~0.28/1,000). These are the creator’s retrospective figures, not independently verified causal results or forecasts for AiNexTech.

Public [AiNexTech LLP Instagram](https://www.instagram.com/ainextechllp/) showed 40 posts and 16 followers, describing business automation, CRM, custom websites and technology solutions. Private insights were not accessed. WiseInvestor has actual engineering evidence (see `docs/performance/2026-12-25-optimization.md` and commit `d4893eb`), so generic hype is unnecessary. The reel is primarily a marketing experiment, not grounds for runtime code changes.

## Six draft concepts (not posts)

| Pair | Control: educational explanation | Variant: educational explanation + sanitized demo |
|---|---|---|
| 1 | Why dashboards sometimes load slowly | Show a synthetic 100-analyst report with query count 401 to 3, explicitly a fixture benchmark; do not claim the whole platform is 35x faster. |
| 2 | Why account isolation matters | Demonstrate two mock tenants, then show an isolated fixture result proving old responses cannot leak into the new session; no real email, IP, balance or broker token. |
| 3 | How trading software should handle limits | Demonstrate mocked order review, per-account quantity validation and kill switch on a fictional account; no real recommendation, P&L, or guaranteed loss prevention. |

For each pair use the same audience/problem, similar duration, thumbnail, call to action and time slot; randomly assign order within each pair. Publish only after the company’s appropriate approver reviews it. A screen capture must be made with synthetic/test records and reviewed for sensitive content before sharing. Do not present private or simulated gains as marketing evidence. Consult the applicable [SEBI advertising requirements](https://www.sebi.gov.in/legal/circulars/apr-2023/advertisement-code-for-investment-advisers-ia-and-research-analysts-ra-_69798.html) and current Common Advertisement Code ([December 2026 circular](https://www.sebi.gov.in/sebi_data/attachdocs/dec-2026/1797592530615.pdf)) with the organization’s compliance reviewer. Do not claim registration, approval, or verified customer returns absent evidence.

## Measurement (free, manual export)

Create a local spreadsheet with: post URL, pair ID, topic, version (control or demo), publish timestamp IST, duration, 24h/7d views, accounts reached, watch time where provided, saves, shares, follows attributable to post, profile visits, qualified inbound enquiries and evidence/limitations. Do not enter individual viewer data or credentials. Missing metrics stay blank, not zero. Use Instagram's own account insights if an authorized owner exports them; avoid scraping private or personal viewer data.

Primary metric: follows per 1,000 accounts reached (if unavailable, use follows per 1,000 views for **both** versions and label the denominator). Secondary: qualified enquiries, saves/shares per 1,000 reached and completion indicators if supplied. Compare at the same seven-day maturity. Use medians across paired posts and keep actual denominators. Exclude no post merely because it underperformed; record deleted/boosted posts separately. Three pairs are a pilot, not causal proof. If useful expand to at least 12 matched pairs; do not buy views or followers.

No account posting, paid service, private data import, or runtime behavior change followed from this review. No before/after business performance yet; the first measurable outcome requires approved posts and seven-day mature insights.

## Post-launch editing and sales workflow (draft)

Retain the useful marketing techniques from days 132, 133, 145 and 148 in one repeatable production lane. Do not copy the creator's footage, branding or income claims. Test this as our own format rather than promising that a particular hook or cut length wins.

1. Pick one concrete customer problem and verified, demonstrable product capability. Draft a one-sentence hook, short explanatory voice-over, and one clear CTA to the appropriate company/demo/enquiry page once approved and live. Never invent a registration status, return, testimonial or customer result.
2. Record a short vertical demo with fictional fixture data (no personal email, IP, account number, broker session, ledger, order, secret or private strategy evidence). Show the actual workflow, not a static claim. Prefer a clear before/after engineering example where the benchmark scope is accurate.
3. Editing checklist: select the strongest original take; cut unnecessary silence; make subtitles legible; use visual zoom/callouts only when they clarify the key action; blur any accidental sensitive fields; create a simple thumbnail; check captions and claims manually. Use already available free editing/screen-recording tools; no paid AI API or new subscription. Use only original/rights-cleared visuals and avoid adding copyrighted music.
4. One reviewer checks the rendered video, customer-facing claims, permissions and CTA link; a human approver controls posting. Keep publication and outreach separate from software release approval. Do not auto-DM, scrape followers or contact users without authorization.
5. At seven days, record the manual aggregate insights and qualified enquiries described above. Prefer actual conversion/qualified demand to views alone; compare like-aged posts and report the underlying denominators. Record feedback as a candidate for the next content batch, not an instruction to change product or trading behavior.

For sales after launch, keep a simple funnel: educational video → approved tenant/brand landing page → enquiry/demo request → qualified conversation. Use the existing landing-page/enquiry functionality rather than creating a parallel CRM unless measured workflow gaps justify it. No content is approved or published by this document.

### Optional local timestamp-based editing lane (Day 123)

The creator visibly demonstrated WhisperX word timings, FFmpeg cuts, subtitles and timed overlay/B-roll manifests. Official projects: [WhisperX](https://github.com/m-bain/whisperX) and [FFmpeg](https://ffmpeg.org/). This is a workflow design, not installed tooling, a benchmark or a produced reel. Use tools already available free; manual transcript/SRT is an acceptable fallback. Never upload raw confidential footage to an unapproved service or install model dependencies automatically.

For an approved original demo, keep an edit sidecar (local, not mixed into app/runtime): `source_video`, `source_duration_ms`, `clip_id`, start/end timestamps, exact speech caption, B-roll asset ID + permission status, reason for cut, reviewer decision. A generic schema is enough:

```json
{"source_video":"fixture-demo.mp4","source_duration_ms":20000,"segments":[{"start_ms":1200,"end_ms":6800,"caption":"Review the order before submitting.","overlay":"original-mock-dashboard.png","asset_rights":"company-created","review":"pending"}]}
```

- Transcribe original footage and review words, speaker and timestamps; remove only genuine dead space, restarts or accidental private content. Never splice words to invent a testimonial or change the claim. Preserve chronology/context and verify trim bounds (nonnegative, increasing, within duration).
- Prepare captions in readable, high-contrast short lines with safe margins clear of the face and right/bottom social controls. Inspect on mobile-sized preview. Add only original or licensed B-roll tied to the corresponding spoken interval; never copy creator visuals. No copyrighted track reconstruction; voice-only is a good default unless a permitted original soundtrack is explicitly needed.
- Render a local preview; check words against actual speech, exact source-frame boundaries, privacy masks, disclosures, CTA link and absence of misleading returns or broker claims. Human approves the final cut/post. Record editing time, correction count, caption mistakes and export defects against a manually edited baseline on the same original clip. Do not claim a speedup until measured on comparable footage.

### Progress-story format and privacy-first funnel

For launch-to-sales content, test a short original story: customer problem → specific work performed → visible synthetic demonstration or truthful scoped engineering result → lesson/limitation → one CTA to an approved page. Do not manufacture a testimonial, display a bank/broker balance or imply a course/strategy caused business results. Free peer review and the matched-content experiment are preferred to purchasing a course. Use aggregate analytics exported by an authorized owner, not visitor-level tracking or a third-party SDK; do not capture customer identity, recommendation/trade details, broker/session identifiers, credentials, raw records or IP addresses in marketing metrics. A later analytics tool would require separate review of consent/disclosure, purpose, retention, data fields, recipients and costs.

### Opt-in comment-to-demo pilot (Day 101)

The reel showed a comment keyword opening a private response with a requested guide. Use a human-operated, no-cost pilot once an approved public demo exists. Start with one helpful resource and one keyword, not a mass DM or automatic follow-up system. Drafts below are not sent or approved for posting.

**Draft reel outline:** “Before placing a trade, know exactly what you're reviewing.” Show the mock order-review screen with fictitious entry, quantity, risk estimate, expiry and reference exit levels; distinguish user confirmation from automatic execution; no real signal recommendation, P&L or promise. Closing line: “Comment DEMO if you want the platform walkthrough and safety checklist.”

**Draft requested reply:** “Thanks for asking! Here's the WiseInvestor demo and checklist: [approved public link]. If you'd like a walkthrough, reply and we can explain the features.” Confirm permission, audience and the live public destination before sending. Do not link a local preview or share personal credentials, internal docs, or private demo records. The user must approve actual posting/outreach; a keyword asking for a resource is not permission for future marketing campaigns.

**Resource draft: order-review safety checklist**
- Verify the account and broker connection are the intended ones. Review the signal timestamp and expiry before any decision.
- Confirm symbol, order type, quantity, price and available funds. Review the account-specific risk/turnover checks and any strategy quantity ceiling. These controls do not guarantee a maximum realized loss.
- Know whether stop/target are reference levels or actual attached broker orders. Never assume an exit order exists; verify broker acknowledgement, fills and open positions.
- If a new entry is unwanted, use available platform pause controls and confirm their scope; existing positions still require management. No automatic liquidation implied.
- This is an explanation of platform review controls, not a trade recommendation or guaranteed outcome. Demo only with synthetic data and organization approval.

Track at a common maturity: keyword comments → unique consented requests → requested link clicks if already available in authorized aggregate analytics → qualified demo enquiries. Keep only aggregate counts in this repo. Prevent duplicate replies; do not scrape or retain investor/broker identifiers. If real demand later justifies automation, request separate approval for official Meta API access, verify current eligibility/private reply limits (see [Meta documentation](https://developers.facebook.com/docs/messenger-platform/send-messages/) and [ManyChat comment trigger guide](https://help.manychat.com/en/articles/17741897-instagram-post-and-reel-comments-trigger)), design a separate marketing system with deduplication and opt-out, rate limits, minimal retention and no third-party password bot. No plan signup or premium tier. No outreach was sent.

### Four-week controlled retention experiment (Day 91)

The creator cited [a real Twitter cascade-size study](https://arxiv.org/abs/1602.01013); its prediction limits are dataset-specific, not a proof about Instagram or financial markets. Do not claim an AI model can reliably forecast viral performance. Run a four-week pilot using paired original demos: same customer problem, similar duration and posting slot, with ONE changed hook, opening pace or format. Keep scripts and the varied factor fixed before posting. Record 24-hour and seven-day metrics from the account owner's authorized [Instagram Reel insights](https://srt.facebook.com/help/instagram/202865988324236/), including views (can include replays), reach/unique viewers where displayed, average watch time and duration, saves/shares, follows, and qualified demo enquiries. Watch time divided by duration is only a retention heuristic, not exact completion rate. Compare medians across paired posts with common maturity; keep failed posts in the record. AI may help check clarity and accuracy of the opening, but the audience supplies actual performance evidence. No new tracking SDK, paid ads, or automatically chosen marketing claims.

### Editing workflow refinements and pre-publication review (Day 80)

Maintain a small hook library organized by problem and verified feature, not copied influencer scripts. Keep `words.raw` and `words.cut` timing manifests separate; confirm duplicate-take selection and any filler/pauses removed still preserve meaning. Remap caption and B-roll timecodes after every cut and verify the final render; a three-word subtitle chunk or fixed silence threshold is merely a testable starting hypothesis. Use original UI captures with fictional data, source/attribution and asset-rights manifest, restrained transitions, no copyrighted track copying. For comparison, measure same clip's total edit time, caption errors and corrections, not creator anecdotes. No new dependency or paid service until a real approved recording exists.

Before posting any content related to securities, ask the responsible organization/compliance or RA reviewer to determine whether the account/entity and item are covered by [SEBI circular section 4.1 (26 February 2026, effective May 1, 2026)](https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1772103201432.pdf#page=2). For covered regulated entities and agents, require the applicable approved registered identity on the handle profile and at the beginning of relevant content (principal/agent and multiple registrations handled as appropriate), not merely in its caption. Do not assume or invent AiNexTech registration. Omit simulated performance/returns and unapproved trade calls. This is a review checklist, not a claim of registration or legal clearance.

For the optional future comment-to-DM API pilot, [Meta's Private Replies guide](https://developers.facebook.com/documentation/instagram-platform/private-replies) specifies one reply to a reel commenter within seven days and follow-up only after a response, within the ensuing 24 hours. Put the requested approved resource in the first reply; never require an unnecessary second message or treat request-folder delivery as a view, conversion or ongoing consent. This is not authorization for any message or integration; start manually only with separate authorized launch approval.
