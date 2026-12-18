---
status: verified
updated: 2026-11-10
source: capture constructor-2026-11-09 (#96–#1271), capture edit-2026-11-10 (toolbar actions), read-only replay of tree selection, live read-only probes 2026-11-10 (edu tree/objects/types)
---

# explorer.aspx – the main constructor window

ASP.NET WebForms page. Everything is a **postback** of the whole form to `/explorer.aspx`; the UI uses async postbacks (UpdatePanel). Helper: `edu_by.webforms.WebFormPage`.

## Async postback mechanics

- `POST /explorer.aspx`, `application/x-www-form-urlencoded; charset=UTF-8`
- Headers: `X-MicrosoftAjax: Delta=true`, `X-Requested-With: XMLHttpRequest`, `Origin`, `Referer`
- Body: **all** form fields from the last page state (`__VIEWSTATE`, `__VIEWSTATEGENERATOR`, `__EVENTVALIDATION`, `ctl00$GuidSession`, `ctl00$Main_Left$GUID_CLASSIFIER`, tree `ExpandState`/`SelectedNode`, `ST_icon`/`ST_pages`/`ST_window`, `PageList`, ...) plus:
  - `ctl00$ScriptManagerWindow = <panel>|<event target>`
  - `__EVENTTARGET`, `__EVENTARGUMENT`
  - `__ASYNCPOST = true`
- Reply: `text/plain` delta, records `length|type|id|content|` (`updatePanel`, `hiddenField` incl. new `__VIEWSTATE`, `pageRedirect`, `error`). The length counts UTF-16 code units, so a supplementary character such as an emoji counts as two. Verified in the [2026-11-30 delta capture](../captures/explorer-delta-2026-11-30.sanitized.json). Apply `hiddenField` values before the next postback.

## Tree (left panel)

- Select a node: target `ctl00$Main_Left$TreeClassifier`, panel `ctl00$Main_Left$UpdatePanel1`, argument
  - section: `sNodeClassifier\1001\1051` (path of IDs from the root)
  - object type: `sNodeTemplate\<group>\<id>` e.g. `sNodeTemplate\Стандартные\534`
  - trash: `sNodeTrashe\<group>\<id+1>`
- Tree node links in HTML: `__doPostBack('ctl00$Main_Left$TreeClassifier','sNodeClassifier\\1001\\1051')`, label after the `<img ... guid=1051>` icon.
- **The tree is lazy.** A fresh GET shows the roots (and whatever the session had expanded); a section's children are rendered only after that section is **selected**. Nodes carry no "has children" marker until then, so listing the whole tree costs one postback per section (~1.4 s each incl. a 0.5 s pause; ~150 KB reply). Measured 2026-11-10 on the test site: 711 sections, 7 levels deep, 711 requests, 17 min. A section given as an ID path (`1001/1041/1201`) is reached with one request per ancestor. The server keeps the current node and the expanded branches per session, across GETs of explorer.aspx.
- **Quirk (verified 2026-11-10):** selecting a node that is **not present in the current tree HTML**, or the node that is **already current** (`ctl00$Main_Left$GUID_CLASSIFIER`), returns an `error|500|` record with no message. The page state stays usable: the next valid selection works. So reveal a section by selecting its ancestors top-down, and skip the request if it is already current (its object list is already on the page).
- Depth-first walking keeps every visited branch visible: siblings of an ancestor stay rendered after a deeper node is selected, so each section is selected exactly once (`Explorer.walk`).
- Node markup: each node is a `<table>` with an optional toggle `<a id="…TreeClassifiern<N>">` and a text element `id="…TreeClassifiert<N>"` – an `<a href="javascript:__doPostBack(…,'sNodeClassifier\\1001\\1051')">` with `<img … guid=<id>>` + title, or for the **selected** node a `<span>` (no postback argument, title in `<span id='SelectTree'>`). Children are inside `<div id="…TreeClassifiern<N>Nodes">`. Template nodes also have an icon link `id="…t<N>i"`. Grouping nodes (Классификаторы, Шаблоны, Корзина объектов, group names) are plain spans.
- Reply panels: `ctl00_Main_Left_UpdatePanel1` (tree), `ctl00_Main_Right_UpdatePanelMainList` (objects), `ctl00_ContentMainMenu_UpdatePanel2`, `ctl00_ContentSecondMenu_UpdatePanel3` (toolbars).

## Object list (right panel)

`<table id='ListElements'>` rows: `<tr guid='<object id>' [class='obj_not_published']>` with a checkbox and `Obj_Open(this)`; text is `<type label>: <title>` (short labels such as `Блок html`, `Граф объект`; the title may be empty or contain `:`). Images have an `<img src=/sm.aspx?guid=<id>>` thumbnail. Opening a row loads `/G_Data/ObjectEditor.aspx?guid=<id>` in an iframe.

**Pagination (verified 2026-11-10):** page size is `ctl00$Main_Right$ST_pages` (10; a user setting, saved by `SettingSave` – not changed by the CLI). The toolbar panel `ctl00_ContentSecondMenu_UpdatePanel3` holds a hidden `<select name="ctl00$ContentSecondMenu$PageList">` whose option values are **0-based page indexes**, shown as a window around the current page plus `<<` / `>>` entries (e.g. on page 6 of 12: `0…10, 11 (>>)`); the selected option is the current page. To change page: async postback, panel `ctl00$ContentSecondMenu$UpdatePanel3`, `__EVENTTARGET = ctl00$ContentSecondMenu$PageList`, field `ctl00$ContentSecondMenu$PageList = <index>` (what `StepByStep('PageList', n)` does). The reply refreshes the list and the pager.

## Toolbar actions (postback targets)

Write actions – follow the planned-write and approval policy in AGENTS.md. Verified in capture edit-2026-11-10 unless marked. Button titles verbatim. All are async postbacks of the full explorer form; the current section is `ctl00$Main_Left$GUID_CLASSIFIER`. Selected objects are passed as `ctl00$Result_Value_2 = id|id|` (trailing `|`).

| Action (title) | `__EVENTTARGET` | Extra fields | Effect |
|---|---|---|---|
| Add section («Добавить новый») | `ctl00$ContentMainMenu$MyButtonAddClassifier` | current section = parent | creates a child section named `New` (delete-protected) **immediately**, then the UI opens ClassifierEditor on it; the reply's `GUID_CLASSIFIER` is the new id |
| Refresh after editing a section («Изменить») | `ctl00$ContentMainMenu$MyButtonEditClassifier` | | after ClassifierEditor closes |
| Move section («Переместить») | – | | dialog ClassifierMove.aspx (dialogs.md), then a GET of `/Explorer.aspx` |
| Delete section («Удалить») | submit field `ctl00$ContentMainMenu$MyButtonDelClassifierAll = Button` (no `__EVENTTARGET`) | current section | UI first calls `SystemWJG.IsDelClassifier` and shows the counts; deletes the section, the current section becomes its parent. **its objects go to the trash** of their types with an empty `Classifier` (verified 2026-11-10: deleting test section 59791 put its 5 documents into 735 and 7 images into 305); the section itself is gone (no section trash). A protected section (`IsDelete` on) must be saved without protection first |
| Copy section | `Classifier_Copy` button | | not captured |
| Refresh after creating objects («Создать новый объект(ы)») | `ctl00$ContentSecondMenu$ButtonObjectAdd` | | objects are created by AddObject.aspx |
| Refresh after saving an object | submit field `ctl00$ContentSecondMenu$ButtonRePage = Button` | `ctl00$Result_Value = <object id>` | after ObjectEditor saves |
| Copy object («Создать копию») | `ctl00$ContentSecondMenu$ButtonObjectCopy` | `ctl00$Result_Value = <object id>` | new unpublished copy in the same section; the copy got an id from another range (126673 → 6573, 126663 → 6633); it comes **without `Tags` and without languages** (`ListLang$<n>` all unchecked, 6 HTML blocks 2026-11-13) – list modules then skip it, so set both after copying (`edu object set ID --set Tags=… --lang Русский`) |
| Move objects («Переместить объекты») | `ctl00$ContentSecondMenu$ButtonObjectMove` | `Result_Value_2 = id|`, `Result_Value_3 = <target section>` (from SelectClassifier.aspx) | object leaves the list |
| Sort objects («Сортировать») | `ctl00$ContentSecondMenu$ButtonObjectSort` | | refresh after ObjectsSort.aspx saved the order |
| Move to trash («Переместить в корзину») | `ctl00$ContentSecondMenu$ButtonObjectDel` | `Result_Value = <id>`, `Result_Value_2 = id|` | from a **section**: object goes to its type's trash (verified 2026-11-10: it heads the trash list, `Classifier` = `''`). From a **trash node** the same target deletes permanently (see Trash below) |
| Restore from trash | see Trash below | | |

## Trash («Корзина объектов») – verified 2026-11-10 on own test objects

- One trash node per object type: `sNodeTrashe\<group>\<type id + 1>` (e.g. `…\Стандартные\735` for 734, `305` for 304). Selecting it shows that type's deleted objects in the normal list, newest id first, with the pager (`305` had 71 pages). After selection `GUID_CLASSIFIER` = the trash id (e.g. `735`), and the node is rendered as the selected `<span>` without a postback argument – don't select it again.
- Toolbar in a trash node: «Восстановить объекты» (`ButtonObjectMove`) and «Удалить объекты» (`ButtonObjectDel`), plus select all / none and search.
- **Restore** = move: the UI opens SelectClassifier.aspx for the target section, then async postback, panel `ctl00$ContentSecondMenu$UpdatePanel3`, target `ctl00$ContentSecondMenu$ButtonObjectMove`, `ctl00$Result_Value_2 = id|id|`, `ctl00$Result_Value_3 = <target section id>`. The object leaves the trash and its `Classifier` is the target again.
- **Permanent delete**: the UI asks twice («Удалить N объект(ов)?», «Потверждение удаления»), then postback target `ctl00$ContentSecondMenu$ButtonObjectDel` with `ctl00$Result_Value_2 = id|id|`. Afterwards ObjectEditor.aspx answers a 157-byte script `parent.Show_Error('No object.<br/>Invalid attempt to read when no data is present.')`. **Irreversible** – never select all in a trash node; other people's deleted objects live there.
