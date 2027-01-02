# Changelog

Versions follow MAJOR.MINOR.PATCH. The number lives in the `VERSION` file and is shown in Settings → Data.
Bump it with each release: PATCH for fixes, MINOR for new features, MAJOR for changes that need action from you.
Changes that touch the database add a migration (see `db.py`), so upgrading keeps your data.

## 2.5.0
The database gets one new column (schema 12); upgrading does it by itself and keeps a copy of the old database.
### Added
- Notes are now two fields: **Listing notes** are copied with "Copy listing text", **Internal notes** never are.
  Notes you already had are now internal notes. Move the text that buyers should see to Listing notes.
- Both are searchable, copied by "Add more like this", and have their own column in the CSV export and import. A "Notes" column in an older CSV file goes to Internal notes.

## 2.4.3
Fixes from a check of the whole project. The database does not change.
### Fixed
- Add item: photos picked for a new item were lost without a question when you left the page before saving.
- Add item: if the connection dropped right after saving, the form stayed up and saving again added the item twice.
- Photos: a picture with a transparent background turned black. It now gets a white one (photos uploaded before keep the black).
- Sale window: the fee shown before saving could be 1 cent off from the fee that was saved.
- Download photos: an asset tag with a "/" or ":" (from a CSV import) made stray folders or file names Windows can't open. Those characters become "_" in the file names.
- Dropdowns: typing a choice and pressing Enter could pick another one that contains it ("SATA" gave "M.2 SATA"), and Enter without typing replaced the choice with the first one in the list.
- CSV import: a row with quantity 0 was imported as one piece in stock. It is now skipped (an empty quantity still means one).
- An asset tag with a "/" (from a CSV import) could not be looked up, so its QR label did not open the item.
- With a password set, the browser could not load the home-screen app description (manifest).
- Settings → Dropdown lists showed "[object HTMLDivElement]" text instead of the choices, so they could not be renamed, merged, archived, deleted or reordered.
- After renaming a choice or field, or changing "In title", the item form kept the old names until a reload, and "Auto" put them in the title.
- A stray file in the photos folder (such as a Mac's .DS_Store) made every new backup impossible to restore.
- Settings → Categories: the options box for a new dropdown field was hidden until you switched the type away and back.
- Sale window: after emptying "Fee total" the preview showed no fee, but the calculated fee was saved.
- Restoring a tampered backup could make "Download photos" hand out, or deleting an item remove, files outside the photos folder.
- CSV export: a field name starting with = + - or @ could run as a formula in a spreadsheet.
- Photos: a comment stored inside a JPEG, PNG or GIF file was kept in the uploaded photo. It is now removed (photos uploaded before keep it).
- Download photos: an asset tag of ".." (from a CSV import) put a "../" folder in the zip. A leading dot in a tag now becomes "_" in the file names.
- Restore: a damaged or password-protected backup zip gave "Internal Server Error". It now says which file in the zip is the problem. Nothing was or is changed.

## 2.4.2
Fixes from a full review of the code. The database does not change.
### Fixed
- A price or number that is not finished ("12-") was saved as empty or 0 in the form for a new item, the sale window, "Change...", "Add more like this", listings and platform fees. Flipr now says which field is wrong and saves nothing.
- Auto save sends only the specs you changed. A page still open on another device no longer puts back the old RAM or empties the brand after you merged two choices.
- Items with a quantity show their serial numbers one per line again. The page glued them together, and saved that once you typed in the field.
- Two sales of the last piece at the same moment: the second one is refused. Adding items at the same moment no longer fails now and then.
- What you type in another field while a quantity change makes the item sold out is saved. Half of a quantity is no longer saved when auto save happens to run.
- A page that is being replaced by the next one can't be typed in any more; that text was lost.
- "Deleted" and "Sale removed" are only shown when it worked.
- Clearing the date of an old sale no longer moves it to today.
- "This month" on the dashboard leaves out sales with a date in a later month.
- CSV import: "1.234" in a price or quantity is refused (it was read as 1.23). Files with old Mac line ends work. A damaged file gives a message instead of an error 500. Row numbers in the report match the spreadsheet, also after empty lines. A row that is left out adds no dropdown choices, and a row never comes in halfway.
- A number spec can't be "nan" or "infinity" any more; that broke the inventory list.
- Restore: when it fails while putting the photos in place, your photos and data stay as they were.
### Added
- CSV export: "Shipping paid by buyer", so the amounts in a row add up. CSV import: "Units already sold" is taken off the quantity, so sold pieces don't come back.
- `upgrade.sh` first saves a copy of the database in `data/upgrade-backups/` (the last 5 are kept) and only says "Done" when the new version is running.

## 2.4.1
### Fixed
- Sales: filling in "Your shipping cost (label)" replaced a fee you typed yourself by the calculated one, so the profit was wrong. The fee now stays. It is still calculated again when you change the price, the shipping paid by the buyer, the fee % or the platform.

## 2.4.0
### Added
- Auto save: changes to an item's details and specs save by themselves, a moment after you stop typing and when you leave the field, the page or the app. The bottom of the page says "Saved", or why it could not be saved. A new item is still added with "Save item".
- "Undo changes" puts the details and specs back as they were when you opened the page.
### Changed
- Only the fields you changed are saved, so a page that was still open on another device no longer puts back old values.
- Picking the wrong category no longer loses the specs: go back to the right one and they return.

## 2.3.0
### Added
- Dashboard: "Listed now" is the value of the items you have listed, at their listing prices. An item listed on several sites counts once, at the lowest price; a listing without a price counts at the asking price.
### Changed
- Dashboard: "Value at asking prices" is now called "Total potential". It still counts everything in stock.

## 2.2.0
### Added
- Dashboard: "Needs attention" lists what is missing or odd (no cost, no photos, lowest offer above the asking price, in stock too long, sold without a cost). Click a line to see just those items in Inventory.
- "Other costs" on every item, for parts, repairs or shipping you paid. Profit, the cost in Inventory and the money tied up count both. "Add more like this" does not copy it. Also in "Change...", the CSV export and the CSV import. Schema v11.
- Listings: "Edit" changes the price or link, "End" and "List again" stop and restart one. When the last listing ends, the item goes from Listed to Ready.
- Sales: "Mark shipped" without opening the sale.
### Fixed
- A listing you ended yourself stays ended when you delete a sale.
- The "Condition" list can no longer be renamed or deleted. After that, items with a condition could not be saved.

## 2.1.0
### Added
- "Download photos": all photos of an item (on its page), or of the ticked items in Inventory, in one zip. Several items get a folder each, named after the asset tag and title. The cover photo comes first.

## 2.0.0
One laptop is now one entry. Before, an entry could hold several units, with some details on the entry and others on the unit.
### Changed
- Laptops and computers: every piece is its own entry, with its own asset tag, serial number, specs, condition, cost, price, photos, listings and sale. The separate unit page is gone. RAM, cables and other parts stay one entry with a quantity.
- The first start converts your data (schema v10) and keeps the old database as `inventory.db.v9.bak`. Asset tags and serial numbers do not change, so printed labels keep working. A unit's own specs become the specs of its entry. A sale of several laptops becomes one sale per laptop; the amounts are split and add up to the same total.
- Inventory shows laptops of the same model as one line with a count and price range. Click it to see each laptop, with only what is different (RAM, condition, battery...). Searching opens the lines by itself.
- Settings: "Track each unit" is now "One entry per piece". Turning it on is refused while an item in that category has a quantity above 1.
- CSV import: a laptop row with a quantity or several serial numbers becomes that many entries.
- Recording a laptop sale no longer asks for a quantity or a unit.
### Added
- "Add more like this" on an item: type or scan serial numbers and each one becomes a new entry with the same details and photos. A serial number that is already in stock is refused.
- New laptop: several serial numbers, one per line, make several entries at once.
- "Change..." for the ticked items in Inventory: status, condition, prices, cost and shelf in one go.
- An item's page lists the other laptops of the same model.
### Fixed
- The page of an existing item no longer runs off the side of a phone screen.
### Removed
- API: `units`, `unit_ids` and `/api/units/...` are gone. `serial` and `asset_tag` are plain values of the item. New: `POST /api/items/bulk` and `POST /api/items/{id}/copies`.

## 1.3.1
### Fixed
- Serial numbers and asset tags can no longer disappear with one click. Turning off "Track each unit", or moving an item to a category without it, is refused while units hold serials or their own specs. If only bare asset tags would go, Flipr asks first.
- Recording a sale of a laptop asks which one you sold (asset tag, serial, own specs) instead of always taking the first. The sale shows its units, and editing it can correct a wrong pick.
- Dropdown choices and fields used by a single unit now count as used: they can't be deleted by accident, merging moves the unit along, and hiding a field clears its per-unit values too.
- "Date sold" and "Date acquired" start at today's date where you are. In the evening they used to start at tomorrow's.
- When a photo fails while adding an item, the message says so instead of being replaced by "Item added". Photos that did upload to an existing item show up even if another one failed.
- CSV import reads decimal commas: 12,50 is 12.50, no longer 1250. Unclear numbers such as 1,2345 are reported as a problem.
### Security
- Changes sent by a web page on another address are refused, so a page open in your browser can't restore, import or delete anything in Flipr. Behind a reverse proxy, the Host header must be passed on (including a non-standard port).

## 1.3.0
### Added
- "Take photo" button next to "Add photos": on a phone it opens the camera app and uploads the picture straight away (one picture per tap).
- Photos upload one at a time (one request each), so choosing several phone photos no longer fails with "content too large" behind a proxy with a small body limit; a photo the server still refuses is named in the error.
- App icon (browser tab, home-screen shortcut) is now the sidebar box logo (blue box on white) instead of an "F".
- Per-category setting "Track each unit" (Settings → Catalog → Categories; on for Laptop and Desktop / Mini PC). Tracked: no Quantity box, you add serial numbers and each one is a unit with its own asset tag, so the quantity follows automatically. Not tracked (RAM, NICs, cables): a plain Quantity, a single asset tag and one optional serial, no child items. Schema v8.
- Units: an item with quantity 3 now has 3 units, each with its own asset tag (`FL-000042`), serial number and QR label. Specs, price and photos stay shared on the item.
- The item form lists one row per unit (tag + serial). Raising the quantity adds units with new tags; lowering it removes unsold units (highest first). Tags are never reused.
- Recording a sale marks that many units as sold (lowest free units first); deleting the sale frees them.
- Every unit's tag works in Inventory search and when scanning its QR code. Labels print one per unit (the Labels button on the item, or the printer icon on a unit row).
- Inventory works per unit: the status filter looks at each unit's status (acquired/ready/listed/removed, or sold/shipped from its sale), and Qty shows how many units match. Sell one and it drops out of "In stock" (qty goes down); pick Sold or Shipped to see the sold units. Items with no matching units are hidden.
- Per-unit specs: click an asset tag (in the item's Serial numbers table, an Inventory child row, or by scanning its QR code) to open that unit. It shows the serial and every spec field, and you can change them for just that unit (say one laptop has 16GB while the item says 32GB). Fields you don't touch keep following the item; "Use item value" undoes a change. Schema v9 (`units.specs`).
- Theme choice in Settings > General: Follow the system, Dark or Light (remembered per browser). The system option behaves as before.
- Dropdowns: no more Recent / All groups, one plain list. Lists of sizes (RAM, storage, screen, speed) always sort smallest to largest, so a value you add on the fly (48GB) lands in the right spot instead of at the end.
- Inventory quick tabs: In stock, Acquired, Ready, Listed, Sold, Shipped, Removed, All, each with a count. They replace the status dropdown; category, search and sort still apply on top.
- Inventory: items with several units have an arrow to expand child rows, one per unit (tag, serial, status). Rows follow the status filter.
- Label size 4 x 1 in (label printer).
- CSV import: serials one per line fill the units; CSV export Serial column lists one serial per line.
- Database schema v7 (units table). Existing items get one unit per quantity: the first keeps the item's tag and serial, the others get new tags. A `.v6.bak` copy is kept.

## 1.2.0
### Added
- QR code labels. Each label has a QR code, the asset tag and (optionally) the item title. Scanning the QR code with a phone opens that item.
- Print labels from the item page (Label button) or for many items at once (select them in Inventory, then Print labels). Sizes: sheet of 30 (Avery 5160), plain paper 8 per page, a 2.25 x 1.25 in label printer, and 4 x 6 in. Copies of each, and skipping used spots on a part-used sheet.
- Settings → General: "Address printed in QR codes", so labels link to an address your phone can reach.
- New dependency: `segno` (pure-Python QR generator). Rebuild the container (`./upgrade.sh`) to pick it up.

## 1.1.0
### Added
- Asset tags: every item gets a unique tag like `FL-000042`. Type it in the Inventory search (`FL-000042`, `fl-42` or `fl42`) to jump straight to that item, even if it is sold or hidden by a filter. The tag shows in the Inventory list and on the item page (with a copy button), is in the CSV export, and can be mapped in the CSV import.
- Tags are never reused, even after an item is deleted, and cannot be changed by editing an item.
- Database schema v6: existing items get `FL-<their id>`. A `.v5.bak` copy is kept.

## 1.0.0
First numbered release.

### Added
- Dashboard is the first item in the menu and the landing page; unknown addresses open it too.
- Settings → General: default status for new items, default platform, currency (CAD, USD, EUR, GBP, AUD), and a "stale after N days" limit that highlights old stock.
- Settings → Catalog: categories, fields and dropdown lists in one tab.
- Settings → Platforms & fees: "Saved" feedback, usage counts, and archive/restore instead of delete for platforms in use.
- Settings → Data: counts and sizes, full backup download (database + photos), restore from a backup zip (saves a safety copy first), and CSV import with column mapping and a dry-run check.
- Version number in Settings → Data, in the API docs, and inside each backup.

### Changed
- Database schema v5 (v4: archivable platforms, v5: settings table). Existing databases upgrade automatically and keep a `.bak` copy.

### Fixed
- The Dashboard no longer shows the word "null" when a notice does not apply.
