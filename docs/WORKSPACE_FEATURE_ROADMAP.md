# Galaxy Frog feature list

Galaxy Frog helps people find a useful part of a video or document, ask about it, and see the evidence for the answer.

**Built** means the feature exists in the project. **Partly built** means some of it works today. **Not built** means it’s an idea or part of the plan. Some features live in the older video screen, while others live in the newer private notebook. [Open verification checks](WORKSPACE_VERIFICATION_TRACKER.md)

## Notebooks, sources, and search

- **Private notebooks — Built.** Invited users sign in by email and create notebooks for separate topics. Each account can open its own notebooks and chats.
- **Paste text or upload a document — Built.** Add pasted text, Markdown, PDF, Word, or text files. Open the original passage or PDF page in the source preview.
- **Read a scanned page — Built.** A configured service can read the text from one selected PDF page after the user approves sending that page.
- **Search your notebook — Built.** Find matching words or search for an idea in sources the app has made searchable. Results open the original passage, page, or point in a video. Searching by meaning requires a configured search model.
- **Manage lots of sources — Partly built.** Individual imports and previews work. Bulk imports, clearer progress and retry controls, and a preview of which answers would be affected by permanent deletion are still planned.
- **Research the web — Not built.** Ask using your sources, the web, or both. Open the web pages an answer cites and save useful ones to the notebook.

## Questions, answers, and chats

- **Ask about selected passages — Built.** Pick passages from search results and ask a quick question. Follow the answer’s citations back to those passages.
- **Named chats and saved drafts — Built.** Create or rename a chat, recover an unsent question, and reopen saved answers.
- **Choose what the answer can read — Built.** Pick all eligible sources, specific sources, or exact passages. Exact passages apply to one question. Reusable choices can be remembered for a chat.
- **Stop and recover a saved request — Built.** See whether a request is waiting, running, or done. Stop it or check the same request after reconnecting. A failed question can be restored without replacing a newer draft.
- **Check an answer’s sources — Built.** Open the original passage or page from a citation. When access to the evidence is withdrawn, the app hides the affected saved answer.
- **Save answers about video in notebook chats — Partly built.** The older screen answers video questions. Private notebooks can search and preview already assigned videos. The newer saved-answer flow uses pasted text and document evidence. Saving and reopening answers with exact video evidence is still gated.
- **A simpler Send flow — Partly built.** Sending, progress, and citation previews work. The design still needs a clearer path from adding a source to asking a question to opening the evidence. Advanced model settings should be easy to find when needed and easy to leave alone.
- **Organize and revise chats — Partly built.** Named chats work. Groups, search, pinning, moving, archiving, deletion, and keeping alternate versions of a conversation are still planned.
- **Follow-up questions — Not built.** Understand a question like “Explain that part” using the earlier conversation.
- **Notebook memory — Not built.** Remember useful details in a notebook. Show what the app remembered and why, with controls to edit, delete, or turn it off.
- **Answer preferences — Partly built.** Source and model choices work. Simple controls for answer length, language, or web research are still planned.

## Videos, frames, and favorite moments

- **Import a YouTube video by link — Built in the older video screen.** Paste a supported link. The app reads available captions or, when configured, turns speech into text if usable captions are missing. You can see import progress and retry.
- **Watch and read together — Built in the older video screen.** Play the video next to its transcript. Click a timestamp to jump there.
- **Find or explain a video moment — Built in the older video screen.** Search for what was said or shown where visual evidence is available. Ask a video question or pause and choose **Explain this moment**.
- **Show clear frames in answers — Partly built.** The older screen can show matching frames and hide near-duplicates. The next version should show a few clear, distinct, full frames next to an answer when useful, or show them when requested. Each frame should link to its timestamp.
- **Download images individually or as a ZIP — Not built.** Select a frame or several and download them. Start with uploaded or otherwise export-authorized media. YouTube-derived downloads need a separate policy and rights check. [YouTube developer policies](https://developers.google.com/youtube/terms/developer-policies-guide)
- **Photo gallery — Not built.** Browse, filter, and preview video frames, PDF visuals, and pinned images. Open each one at its source.
- **Love a Moment — Not built.** Tap a heart to save a favorite line, voice, scene, or idea. Keep multiple timestamps or short ranges per video. Reopen a saved moment with the time, your note, and a frame or quote when available.
- **Share a moment as a post — Not built.** Edit the text and picture, preview the post, then copy or share it. Direct LinkedIn posting would require the user to connect their account and give permission. [LinkedIn sharing documentation](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin)
- **Upload a local video file — Not built for users.** Add a recording or video file you have permission to use. Search it, ask questions, and save moments.

## YouTube browsing inside Galaxy Frog

- **YouTube video grid or list — Not built, possible.** Display real YouTube thumbnails, titles, and channels in a Galaxy Frog browse screen. Before you type anything, it could show a popular-video list where YouTube provides one, or videos from a chosen playlist or channel. Each card can let you add the video to a notebook. [YouTube videos API](https://developers.google.com/youtube/data/reference/rest/v3/videos/list) · [YouTube developer policies](https://developers.google.com/youtube/terms/developer-policies)
- **Search YouTube videos and playlists — Not built, possible.** Type a topic or title and show matching public videos or playlists in the same grid or list. Open a playlist to browse its videos. Public search can work without connecting the user’s YouTube account. [YouTube search examples](https://developers.google.com/youtube/data/guides/implementation/search) · [Playlist items API](https://developers.google.com/youtube/data/reference/rest/v3/playlistItems/list)
- **Search inside a playlist or notebook — Partly built.** Searching transcripts in processed videos exists today. The browse screen could also filter titles in an open playlist or the user’s library. Searching what people actually said or showed inside a video requires processing it first.
- **Connect a YouTube account — Not built, possible for supported lists.** With permission, Galaxy Frog could show the user’s playlists and subscriptions. YouTube’s official API doesn’t supply the personalized Home recommendations a person sees on youtube.com. [YouTube playlists](https://developers.google.com/youtube/data/reference/rest/v3/playlists/list) · [YouTube subscriptions](https://developers.google.com/youtube/data/reference/rest/v3/subscriptions/list) · [YouTube Home feed API status](https://developers.google.com/youtube/data/reference/rest/v3/activities/list#parameters)
- **Watch history inside Galaxy Frog — Not built.** Save what people watch in Galaxy Frog and let them clear that history. YouTube’s official API doesn’t return their existing Watch History or Watch Later list. [YouTube playlist limits](https://developers.google.com/youtube/data/reference/rest/v3/playlistItems/list)

## Study tools, display, and pets

- **Video study tools — Built in the older video screen.** Make chapters, summaries, notes, flashcards, and quizzes. Reopen saved versions, jump to the cited part of the video, and export Markdown or JSON.
- **Frog Lab — Partly built.** Video study tools exist. The private notebook still needs editable notes and reports, study tools that use mixed sources, mind maps, saved revisions, and Word and print-ready PDF exports.
- **Workspace layouts and themes — Built.** Switch between Notebook and Focus views and light and dark themes. The Workflow page explains how the app works. Making the app easier to read and navigate on desktop and mobile is still design work.
- **Optional pets — Not built.** A pet is the planned companion. Pick one, interact with it lightly, or hide it. Keep its motion gentle and let people reduce or turn off animations.

## AI settings, sharing, safety, and release

- **Local AI and Provider Settings — Built.** A configured Ollama model can handle supported requests. Provider Settings shows available services and choices for different tasks. Configure Run controls the upcoming notebook question.
- **Review Gemini before sending — Partly built.** See the exact question and excerpts, the model, estimated cost, and limits. Approve Gemini directly or as a backup if Ollama is unavailable before it sends anything. This worked in local tests with simulated Gemini. Live notebook Gemini is off by default. [Verification tracker](WORKSPACE_VERIFICATION_TRACKER.md)
- **Downloadable app for local AI — Not built.** An installed app could run supported AI models on the user’s computer. A hosted web app could also work with a local helper the user installs and permits the browser to contact. [Chrome local access guide](https://developer.chrome.com/docs/modern-web-guidance/guides/security/local-network-access) · [Ollama local FAQ](https://docs.ollama.com/faq)
- **Use your own AI key — Not built.** Add a key for a supported service, see which account pays and what data gets sent, and remove or replace the key when needed. Keep keys private. [OWASP secrets management guide](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
- **Share notebook work — Not built.** Preview and publish selected items to named viewers or through a link you can turn off. Expand sign-in and onboarding for a hosted beta.
- **Safety and abuse protection — Partly built.** Private ownership, approval before certain cloud requests, and some usage limits already exist. Public release still needs clear rules for explicit or harmful requests, safer handling of uploads, abuse reporting, and defensive security checks.
- **Accessibility and speed — Partly built.** The owner checked layout, keyboard navigation, focus return, and saved citations. Screen-reader checks and large-notebook speed tests stay open. Measure how quickly the screen loads, reacts to clicks, and stays steady while content appears. [Core Web Vitals](https://web.dev/articles/vitals)
- **Handle more users and launch publicly — Not finished.** Test many users at once, reliable sign-in emails, recovery, billing limits, and answer quality. Verify the hosted app can keep working while the developer’s computer is off.
- **Help people find the public site — Not finished.** Improve search listings and sharing previews for public pages. Private notebooks and chats stay behind sign-in.

[Workspace redesign plan](WORKSPACE_REDESIGN_PLAN.md) · [Delivery checkpoints](../PLANS.md#active-program--workspace-redesign)
