# Publish a news item (MCP tools)

A news item is an object of type **534 «Новость»** with fields `dt_text` (date `dd.mm.yyyy`, required), `zag` (headline), `name` (annotation shown in the news list), `txt` (body HTML). Its photos are separate **image objects (304)** in the same section, left **unpublished** and shown inside `txt` with `<img src="sm_full.aspx?guid=<image id>">`, as the site's own news are built. The news object also takes its own picture – the **cover** that news lists show via `sm.aspx?guid=<news id>` (without it they show an empty placeholder): give every news item with photos its first photo as the cover.

Every write tool first returns a preview. Check it and call again with `confirm_token`. Requested publication and supporting writes need no additional user approval.

## Inputs – ask for what is missing

Date, headline, annotation (write one from the supplied text if none is given), body text (don't invent facts, names or numbers), photos (image files inside the server's repository), publish when asked to add, post or publish news, or keep unpublished when a draft is requested.

## Steps

1. `edu_session_status`. If it isn't valid, the user logs in (`./edu session login`, captcha).
2. Find the news section. Usually «Архив новостей» (e.g. `1001/1431/1031`); if `.session/notes/site.md` names it, use that, else use `edu_tree` (depth 2) or ask. Call `edu_objects(section, pages=1)` and `edu_object(<a recent news id>)` to copy the site's HTML style.
3. Photos, created before the news so the news comes out above them:
   - For a requested collage, call `edu_photo_combine(paths, output)` with the input paths in display order and a new JPEG path inside the repo, then use that output as one photo.
   - `edu_object_create(section, type_id="304", count=N)` → preview → apply with `confirm_token` → `result.ids`.
   - for each: `edu_object_upload_image(id, path)` (`shrink` is on by default) → preview → apply with `confirm_token`.
   - leave them unpublished.
4. Compose `txt`: paragraphs of the text, then one paragraph per photo:
   `<p style="text-align: center;"><img src="sm_full.aspx?guid=<image id>" width="800" /></p>`.
   Use plain HTML: no scripts, no external images. Documents go in as links (`<a href="https://…">`).
5. `edu_object_create(section, type_id="534", values={"dt_text": "10.11.2026", "zag": "…", "name": "…", "txt": "…"})` → check the preview → apply with `confirm_token`. Take the id from `result.ids`, since ids are reused.
6. Cover: `edu_object_upload_image(<news id>, <path of the first photo>)` → preview → apply with `confirm_token`. Skip it for a news item without photos.
7. `edu_object(<news id>)`: check the fields and cover. The page shows only after publishing.
8. Before publishing, call `edu_objects(section, pages=1)` again and read farther if needed. Compare the draft's `dt_text` with the existing published news in display order. Skip images and drafts, compare calendar dates, and use `edu_object(<id>)` if a date is unclear.
   - Keep newer news above the new item. Insert it before the first older item, or after the last dated item if all are newer or on the same day. Keep existing same-day items in their current order, ahead of the new one. If the archive already has conflicting dates around the insertion point, show the conflict before changing the order.
   - Skip sorting if the item is in the right place. Otherwise, take the complete current ID order, including unpublished images and drafts, and move only the relevant news IDs. A read-only `edu_object_sort(section, order=[<new-id>])` returns the complete required ID list in its validation message when the archive has other objects. Use that list as the starting order.
   - Preview `edu_object_sort(section, order=<all IDs in new order>)`. Check the dates and headlines around the insertion point. Apply with `confirm_token` while the item is still a draft and check `result.verified`.
9. Unless the user requested a draft: `edu_object_update(id, published=true)` → preview (`published: false → true`, level `publish`) → apply with `confirm_token`.

## Verify and errors

- `result.verified: true` means it was re-read and matches. If false, show `result.mismatch` and don't retry blindly.
- After publishing, check `edu_objects(section, pages=…)` for the expected dated neighbors and publication state. Check the same order in the public archive and the headline and photos at the item's `public_url`.
- A body that is one bare `<p>…</p>` is stored without the `<p>` tags. That is normal.
- "only images upload": put a link to the document instead. "could not shrink": crop the photo or ask for a smaller one.
- Edit later with `edu_object_update(id, values={...})`. A published news item changes on the site at once, so check the preview before applying. If you change `dt_text`, check its neighbors again and preview any necessary reorder.
