# What Galaxy Frog still needs

Galaxy Frog’s main job is to help someone bring in a video or document, ask a question, and see the part of the source that supports the answer. This list records the remaining roadmap and new feature ideas. The new ideas have no delivery order yet.

## Finish the basic experience

| Feature | What it should do |
| --- | --- |
| **A clearer workflow** | Make **Add a source → Ask a question → See the answer → Open the evidence** easy to follow. Give people one clear Send action, show what is happening, and make failures easy to recover from. Keep model settings in an advanced area people can open when they need it. |
| **Saved answers about videos** | Bring the older video question features into the private notebook’s saved chats. Reopening a video answer should take people back to the exact moment or frame it used. The older video screen can answer questions today. This saved notebook path is still gated. |
| **Easier source management** | Add several sources at once, show which ones are ready or only partly searchable, and make retry easy. Explain the difference between removing a source from a notebook and permanently deleting it. Show which saved answers would be affected before deletion. |
| **Better reading on phones and desktops** | Make it easy to switch between sources, chats, and previews without losing your place. Improve spacing, visual hierarchy, touch controls, keyboard access, and spoken screen-reader support. |

The latest answer flow has passed local tests with simulated providers. Open checks for coverage, accessibility, performance, hosted rollout, and real providers live in the [verification tracker](WORKSPACE_VERIFICATION_TRACKER.md).

## Features already in the plan

| Feature | What it should do |
| --- | --- |
| **Organize chats** | Group, find, pin, move, archive, or delete chats. Edit an earlier question to try a different direction while keeping the original. Ask for another answer and keep both versions. |
| **Follow-up questions** | Keep enough of the earlier discussion to understand a question like “Can you explain that part?” Keep the sources visible so the user can check what supports each answer. |
| **Notebook memory** | Remember useful details for a specific notebook. Let people see what was remembered and why, edit or delete it, or turn memory off. |
| **Answer options** | Let people choose things like answer language, length, or research mode where supported. Keep the ordinary question box simple. |
| **Frog Lab** | Save an answer as an editable note or report. Make study materials and mind maps from notebook sources. Keep earlier versions and export work as Markdown, JSON, Word, or print-ready PDF. The older video screen already has basic study tools and exports. |
| **Gallery** | Browse video stills, PDF pages and figures, and pinned visuals. Filter, preview, and open each item at its source. The older video screen can already show some frames in search results. |
| **Web research** | Let people search their own sources, the web, or both. Show links for web claims and let people save a useful page to a notebook. The current plan names Tavily for search. |
| **Sign-in and sharing** | Expand sign-in and onboarding for a hosted beta. Share selected items with named viewers or by a link the owner can turn off. Show what will be shared before publishing it. |
| **Public release** | Verify that the hosted app works while the developer’s computer is off. Check sign-in email delivery, cost and usage limits, recovery, accessibility, and abuse prevention. Track how well answers match their sources as the product grows. |

[Workspace redesign plan](WORKSPACE_REDESIGN_PLAN.md) · [Checkpoint list](../PLANS.md#active-program--workspace-redesign)

## New ideas to add to the backlog

### Show, save, and download useful frames

- **Frames in answers.** When the question is about something visible, show a few clear, distinct, full frames that help answer it. Let people also ask explicitly to see frames. Each frame should show its time and jump to the video. Keep the original full image available even if the preview uses a thumbnail.
- **Select and download.** Open a full image, select one or more, and download them individually or in one ZIP. Start with uploaded or otherwise export-authorized media. Treat YouTube-derived frame downloads as a separate policy and rights decision. [YouTube developer policy guide](https://developers.google.com/youtube/terms/developer-policies-guide)
- **Gallery as the home for images.** Browse useful frames, saved moments, PDF visuals, and pins in one place. Save, filter, preview, and download eligible images from there.

### Love a Moment

- Put a **Love this moment** button beside the player. Save a timestamp or short range when a line, voice, scene, or idea stands out. A video can have many saved moments.
- Add a **Loved moments** list. Each item can show its time, a short quote when a transcript is available, an optional image, and your note. Jump back, edit the name or range, or remove the bookmark.
- Later, turn a moment into an editable post draft. Preview the words, image, and source link before copying or sharing. Adding direct LinkedIn posting would require connecting the account and granting posting permission. [LinkedIn sharing documentation](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin)

### Use your own computer or your own AI key

- **Download Galaxy Frog.** An installable desktop app can run supported AI models on the person’s computer. A hosted website could also work with an installed local helper if the user allows the connection and the browser supports it. The hosted server’s local Ollama setup runs on the server’s machine. [Chrome local access guide](https://developer.chrome.com/docs/modern-web-guidance/guides/security/local-network-access) · [Ollama local FAQ](https://docs.ollama.com/faq)
- **Use your own API key.** Give users a simple account setting for supported services. Each service needs support for its models, costs, and data rules. Show which service will get the request and whose account pays. Protect keys from other users and logs, and let the owner remove or replace them. [OWASP secrets management guide](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)

### Bring in and find more videos

- **Upload a video file.** Let people add a downloaded video, recording, or lecture file they have permission to use. Process its speech, make searchable moments, and show progress. This is a new user-facing import path.
- **Browse YouTube inside Galaxy Frog.** Let people search public videos and, after connecting their account, browse supported lists such as their playlists and subscriptions. Search titles inside Galaxy Frog’s library and search within videos Galaxy Frog has processed and is allowed to use. [YouTube search](https://developers.google.com/youtube/data/reference/rest/v3/search/list) · [Playlists](https://developers.google.com/youtube/data/reference/rest/v3/playlists/list) · [Subscriptions](https://developers.google.com/youtube/data/reference/rest/v3/subscriptions/list)
- **Watch history.** Save what people watch inside Galaxy Frog, with controls to clear it. YouTube’s official API leaves Watch History and Watch Later empty. A one-time file import could be explored separately if the user has a suitable export. It would be separate from live sync. [YouTube playlist API](https://developers.google.com/youtube/data/reference/rest/v3/playlistItems/list) · [Google data exports](https://support.google.com/accounts/answer/3024190)

### Make the app safer, faster, and more enjoyable

- **Optional pets.** Let people pick a frog or another companion, interact with it lightly, or hide it. Keep motion gentle and respect reduced-motion settings. The existing plan already includes companions. The pet interactions are an extension of that idea.
- **Safety and privacy.** Define which explicit or harmful requests the app should refuse. Keep files, chats, keys, previews, and downloads private. Safely handle untrusted uploads and instructions hidden in sources. Require permission before sending private evidence to an outside service or publishing it. Add rate limits, abuse reporting, and defensive security checks.
- **Speed and stability.** Measure how quickly the main screen appears, how fast clicks respond, and whether the page jumps as it loads. Also measure waits for search, answers, and video processing. Test on mobile and slow connections. [Core Web Vitals](https://web.dev/articles/vitals)
- **Handle more users and larger notebooks.** Test simultaneous uploads and questions, keep long tasks in the background, set clear limits, and check that interrupted work recovers without running twice.
- **Help people find the public site.** Give public pages clear titles, descriptions, useful content, and sharing previews. Keep private notebooks and chats behind sign-in.
