# The phone app

The phone page (`pi/deck-ui/m/`, served at `/m`) as an iOS app: the same
deck-api, the same live frame and the same routes, in one column for a thumb.
Built with Expo on the Mac and installed straight onto the owner's phone. No
TestFlight, no App Store, no EAS, no Expo account.

`/m` stays: it is the fallback from any browser.

What the app has that the page does not:

- **The token in the Keychain**, sent in an `Authorization` header. Never in
  an address.
- **The phone's own microphone and speaker**, always: HOLD TO TALK records
  16 kHz PCM and plays his reply through the loudspeaker. No HTTPS page, no
  silent first play, no earpiece.
- **DougVoice still listens too.** A second, smaller button borrows
  DougVoice's ears in the house, as the page's button does on plain HTTP.
- **A share-sheet target, "Ask Douglas".** Sharing a photo, a link or text
  from any app opens the app on a sheet with what was shared and a note,
  filled in with "What can you tell me about this?". SEND puts it through the
  same queue as a typed question.
- **Addresses that open.** A web address in something Douglas wrote in the
  chat (the sources Old Man Doug brings back for him) can be tapped and
  opens in the browser: `http` and `https` only, and the address shown is
  the one opened.
- **Notifications with the app closed**: a new warning or critical notice, a
  change of Douglas's waiting for a yes, a machine that has stopped
  answering.

Where the page is one long column, the app gives each part of the deck a
page of its own, reached from the menu button in the top bar: WORKSTATION,
DOUGLAS, NOTICES, MEMORY, CONVERSATIONS, WHAT HE MAY USE, CAMERAS, WALL-E,
FLEET and THIS PHONE. The menu says what there is to say beside each (ONLINE, 2 NEW,
WAITING FOR A YES), the button carries a mark when something wants looking
at, and the app opens on the page it was last on. A notification that is
tapped opens the page it is about.

The rules of the deck hold here as on the page: everything shown is
observed, every command that starts or stops something is a hold, and a
missing reading is a dash, never a zero.

## What the Mac needs

- Xcode, signed in with the developer account (Xcode > Settings > Accounts),
  with the iOS platform installed (Xcode > Settings > Components)
- CocoaPods: `brew install cocoapods`
- Node (LTS) and git
- Tailscale, on the same tailnet as node1, so the Simulator reaches deck-api

The phone needs the Tailscale app running, as it does for the page.

## Before the first build

Two things in `app.json` are yours to set:

- `expo.ios.bundleIdentifier`: `com.dougmissioncontrol.phone` as it stands.
  It has to be unique to your developer account; change it if Xcode says it
  is taken. The share extension and the push topic follow it.
- `expo.ios.appleTeamId`: add your ten-character Team ID (developer.apple.com
  > Membership details). With it both targets, the app and the "Ask Douglas"
  share extension, are signed without opening Xcode. Without it, open
  `ios/Doug.xcworkspace` once and pick the team for each target under
  Signing & Capabilities.

## Build and install

```bash
cd phone
npm ci
npx expo run:ios                              # the Simulator
npx expo run:ios --device                     # the phone, on a cable or the same network
npx expo run:ios --device --configuration Release   # a build that needs no Mac running afterwards
```

`expo run:ios` generates `ios/` from `app.json` (it is not kept in the
repository), runs `pod install`, builds, signs and installs. A debug build
loads its JavaScript from Metro on the Mac, so the Mac has to be running and
reachable; the `Release` build carries its JavaScript and runs on its own.
An install lasts a year with the paid account.

After changing `app.json` or adding a native module: `npx expo prebuild
--clean --platform ios`, then build again.

## First run

On node1: `sudo ./pi/mobile-https.sh` once (the app needs the HTTPS address;
iOS refuses plain HTTP and the app carries no exception), then
`sudo ./pi/mobile-link.sh`, which prints `https://…/m?token=…` and a QR code.

In the app: SCAN THE QR CODE, or paste the whole link. The app keeps the
address and the token from it. A 403 from any route shows this screen again.
HOLD TO FORGET THIS PHONE'S LINK, at the bottom of the deck, takes both out
of the Keychain.

## Notifications

node1 sends them through Apple's push service, with a key from the developer
account. Once:

1. developer.apple.com > Certificates, Identifiers & Profiles > Keys > +,
   tick "Apple Push Notifications service (APNs)", download the `.p8`, note
   the Key ID.
2. Copy the `.p8` to node1 and run
   `sudo ./pi/push-setup.sh AuthKey_XXXX.p8 <Key ID> <Team ID> [bundle id]`.
3. In the app, on a real phone: NOTICES ON THIS PHONE > TURN ON, then SEND A
   TEST.

deck-api signs with `openssl` and sends with `curl`, both on the Pi already;
nothing is installed. What goes through Apple is the notice's own sentence.
Of a change waiting for a yes only its kind goes: the words that were read
back are read in the app, where the yes is given. `sudo ./pi/push-setup.sh
off` takes the key and its settings away again.

A Simulator has no token from Apple, so this part is tested on the phone.

### A page from Douglas

Where Douglas is set up to page (`DOUGLAS_PAGE=1` on Douglas; the main
README has the whole of it under "A page: a doorbell, not a key"), node1
sends one more kind of notification: "Douglas is paging you. He is waiting
for your yes. Open the app to read it and answer." It says nothing of what
the change is, where it was asked or why he rang, because a locked screen
shows it to whoever picks the phone up. Beside the words it carries the
change's number.

- **A tap opens the change.** WAITING FOR YOUR YES, a page of its own: who
  asks and on which line, what kind of change, when and how long it still
  waits, how his page stands, his reason (headed as his own words), and the
  read-back word for word. The plain "waiting for a yes" notice opens the
  same page. So does a link, `dougdeck://approval/<number>`.
- **Tapping a page says it was seen.** The app tells node1 so for the
  number the notification carried, and every screen then shows SEEN. That
  is not an answer. SEEN on the card does the same for a page that arrived
  with the app already open.
- **APPROVE is a hold and then a question.** The hold arms it; an alert
  then names what is being approved, and "Approve" there is the yes.
  REFUSE is a tap.
- **Too late is said, not guessed.** A change that was answered on another
  screen, ran out of time or was set aside before the phone got there:
  the page says which, and where and how long ago where node1 still knows,
  and there is nothing to press. An answer sent for a change that has
  since gone is refused by node1 and the refusal is shown.
- **The number on the icon** is how many changes are waiting (he holds one
  at a time, so 1 or none). node1 sets it with each notification and takes
  it off when the change is settled; the app sets it from the live frame
  while it is open.
- **With the app in front** a page still shows as a banner, and sounds. The
  mark under the top bar (`DOUGLAS PAGING · 0:42`) is on every page of the
  app while a change waits, and leads to it.
- **What his code editor has is shown, and not answered.** When Douglas has
  handed calls to the code editor's agent mode and the editor has not come
  back (most likely it is asking, in the editor, whether to run them), the
  mark reads `DOUGLAS WAITING · EDITOR · 0:42` and the same page says how
  many calls and since when. The notification about it says only
  "Something of his is waiting on you. Open the app to see what." There is
  SEEN and no APPROVE or REFUSE: the answer is given in the editor. It is
  not counted on the icon.

The notification is marked time-sensitive. iOS honours that, and lets it
through a Focus, only if the app has the Time Sensitive Notifications
capability: in Xcode, the Doug target > Signing & Capabilities > + Capability
> Time Sensitive Notifications (or `"entitlements":
{"com.apple.developer.usernotifications.time-sensitive": true}` under `ios`
in `app.json`, then `npx expo prebuild`). Without it a page is an ordinary
notification. It is left out of `app.json` on purpose: it changes what the
provisioning profile must carry, and that is the owner's to decide.

### Checking a page on a real phone

None of this has been run on a phone: it was written on a machine that
cannot build the app. Before relying on it, with the app rebuilt and
installed, NOTICES ON THIS PHONE on, and `DOUGLAS_PAGE=1` on Douglas:

To make him page: on the chat page (Open WebUI, "douglas"), ask for
something that needs a yes ("note that the kettle is descaled", then
"forget that"). He reads it back and says it waits in Mission Control. If
he does not page by himself, `journalctl -u douglas-voice -o cat | grep -i
page` on Douglas says whether he was asked and what he answered.

1. **Locked.** Lock the phone, make him page. Within about ten seconds:
   one notification, with a sound, reading exactly "Douglas is paging you /
   He is waiting for your yes. Open the app to read it and answer." Nothing
   of the change on the locked screen, with previews on. Open it from the
   locked screen: after Face ID the app opens on WAITING FOR YOUR YES with
   that change, the pill reads SEEN within a few seconds, and the panel's
   top bar goes from pulsing `DOUGLAS PAGING` to steady `DOUGLAS WAITING ·
   SEEN`.
2. **In the background.** App open, then home screen. Make him page: a
   banner, the icon shows 1. Tap the banner: the same page, the same SEEN.
3. **Closed.** Swipe the app away. Make him page, tap the notification: the
   app starts and lands on the change, not on the page it was last left on.
4. **In front.** App open on any other page. Make him page: a banner with a
   sound, and the amber mark under the top bar pulsing. Touch the mark: the
   change. Touch SEEN: the mark goes steady.
5. **Approve.** HOLD TO APPROVE, then the alert: "Not yet" changes nothing
   and the change still waits; "Approve" does it. The panel shows APPROVED
   ON THE PHONE for half a minute, its top bar clears, the icon's number
   goes.
6. **Refuse**, on another change: REFUSED ON THE PHONE on the panel.
7. **Answered elsewhere.** Make him page, answer on the panel, then tap
   the notification on the phone: "The change you came for was approved on
   the panel…", and no buttons.
8. **Too late.** Make him page and wait out the three minutes before
   tapping: "…was not answered in time. Nothing was changed."
9. **Twice.** Ask for two changes inside two minutes: the second is not
   paged (the cooldown), still gets the plain notice, and the journal on
   Douglas says why.
10. **Do Not Disturb or a Focus.** With one on: without the Time Sensitive
    capability the page is held like any notification; with it, it comes
    through.
11. **No network on the phone**, then back: the notification arrives late
    or not at all (Apple keeps the newest one); the app, opened, shows what
    is true now.

What each step should leave behind: a line for every page, "seen",
delivery and outcome in WHAT HE DID, by the change's number; `pages` in
`/api/push` on node1 counting what was sent and what failed.

## Layout

```
App.tsx              the shell: the Keychain, the live frame, the cards in order
src/deck.tsx         the one way the app talks to deck-api: deadlines, the header, the stream
src/douglas.ts       his state, the question queue, this phone's microphone and speaker
src/Gate.tsx         the first-run screen: scan or paste the link
src/ShareSheet.tsx   "Ask Douglas" from another app
src/push.ts          Apple's device token, handed to node1; how a notification is shown; the icon's number
src/cards/           one file per card of the deck
src/cards/Approval.tsx  a change waiting for a yes: among his other things, and on a page of its own
src/lib/             the pure logic, ported from pi/deck-ui/js: what is said, and when
src/cards/Gallery.tsx   PhotoLab: the pictures he made, kept; one opened over the whole screen, and how it was made
src/lib/pages.ts     the pages, what the menu says beside each, and where a notification or a link leads
src/lib/gallery.ts   PhotoLab's pure part: what a list answer is made into, "not recorded", the names and addresses
src/lib/owner.ts     an answer, a page and its four states, the switches: the panel's words
__tests__/           tests of src/lib
```

`src/lib` has no React and no native module in it, so all of it runs in
node. The wording is the page's, kept on purpose.

## Tests

```bash
npm run typecheck
npm test
```

Both run in CI on every pull request (the `phone` job). The iOS build is not
run there: it needs a Mac and a signing identity.

## What has and has not been run

Run in the iOS Simulator (iPhone 18 Pro, iOS 27.2) against the real node1
over the tailnet: the build, the first-run screen, the live frame, every
card with real readings, the memory list, a hold, and a typed question
taken by Douglas and shown in the log.

Installed on an iPhone 16 Pro as a `Release` build, where the owner reports
that it works.

Push: the key was installed on node1 with `pi/push-setup.sh`, the phone
registered itself, and SEND A TEST arrived on it. Not yet seen: a
notification raised by a real notice, by a change waiting for a yes, or by a
machine that stopped answering.

A page from Douglas, the page a change is answered on, the link, the icon's
number and the mark under the top bar: typechecked, and their logic tested
in node (`__tests__/page.test.ts`). Not built and not run, in a Simulator or
on a phone. "Checking a page on a real phone" above is the list.

PhotoLab (the page, `src/cards/Gallery.tsx`): typechecked, and its logic
tested in node (`__tests__/gallery.test.ts`): what a list answer is made
into, every field of how a picture was made saying "not recorded" when it
is missing, the body of a list, the names and the addresses. Not built and
not run, in a Simulator or on a phone, and never against the gallery's
routes, which were written at the same time: the grid, the picture over the
whole screen, the share sheet's Save Image, delete, restore and the hold to
purge have not been seen working. It reads `at` as seconds, `kind` as the
picture's type, and sends a collection's id back as it came.

A device build from the command line needs Xcode to be allowed to make the
provisioning profiles the first time, which `expo run:ios` does not ask for:

```bash
cd phone/ios
xcodebuild -workspace Doug.xcworkspace -scheme Doug -configuration Release \
  -destination "id=<the phone's UDID>" -allowProvisioningUpdates build
xcrun devicectl device install app --device <UDID> \
  ~/Library/Developer/Xcode/DerivedData/Doug-*/Build/Products/Release-iphoneos/Doug.app
```

`xcrun devicectl list devices` gives the UDID. After that first time,
`npx expo run:ios --device --configuration Release` works too.
