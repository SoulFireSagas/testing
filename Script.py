# Replace the entire Script.py with:

class script(object):

    START_TXT = """👋 Hello {}, {}

Welcome! I am <a href="https://t.me/{}">Sucy #1</a>, a powerful autofilter bot✨, I can provide any movie or TV series instantly! Just add me to your group and make me an admin to unlock my magic.🥰

✨ Let's get started!"""

    MY_ABOUT_TXT = """<b>About us..</b>

<blockquote>‣ Made for : <a href='https://t.me/Movies_Arc'>Movies Arc</a>
‣ Owned by : <a href='https://t.me/SSadminRobot'>SS Admin</a>
‣ Developed by : <a href='https://t.me/SS_botz'>SS_botz</a></blockquote>"""

    STATUS_TXT = """<b><blockquote>╭────[ 🗃 Database 0 🗃 ]────⍟
│
├⋟ All users ⋟ <code>{}</code>
├⋟ Premium users ⋟ <code>{}</code>
├⋟ All groups ⋟ <code>{}</code>
├⋟ Used storage ⋟ <code>{}</code>
│
├────[ 🗳 Database 1 🗳 ]────⍟   
│
├⋟ All files ➤ <code>{}</code>
├⋟ Used storage ➤ <code>{}</code>
│
├────[ 🗳 Database 2 🗳 ]────⍟   
│
├⋟ All files ➤ <code>{}</code>
├⋟ Used storage ➤ <code>{}</code>
│
├────[ 🤖 Bot Details 🤖 ]────⍟   
│
├⋟ Bot uptime ➤ <code>{}</code>
│
╰─────────────────────⍟</blockquote></b>"""
    
    NEW_GROUP_TXT = """#NewGroup
Title - {}
ID - <code>{}</code>
Username - {}
Total - <code>{}</code>"""

    NEW_USER_TXT = """#NewUser
★ Name: {}
★ ID: <code>{}</code>"""

    # Spell check messages
    SUGGESTION_TXT = """Hello {}.

I couldn't find the exact **{}** you requested 😂

Did you mean one of these? 🐢"""
    
    NOT_IN_DATABASE_TXT ="""Hello {}.
    
I can't find {} in my database, or it may not have been released yet! 😂
    
You can also send a request to my owner

You can use Google Search to check related results or verify the title 👁️"""

    NOT_THERE_TXT="""Hello {}.

If your request {} is not in the suggested results, it means no matching results were found online ❌

You can also send a request to my owner 👁️

You can also use Google Search to verify or find the correct title 👁️"""

    REQUEST_SENT_TXT = """Hello {}.

✅ <b>Request Sent!</b>

Your request for '{}' has been sent to my owner.
They will add it to the database soon.

Thank you for your suggestion! 🙏"""

    
    FILE_CAPTION = """<b>File Name:
[📁 {file_size}] {file_name}


BY @Movies_Arc</b>"""

    WELCOME_TEXT = """👋 Hello {mention}, Welcome to {title} group! 💞"""

    COMMAND_TXT1 = """<b>Here is bot admin commands 👇


/index_channels - to check how many index channel id added
/stats - to get bot status
/delete - to delete files using query
/delete_all - to delete all indexed file
/broadcast - to send message to all bot users
/grp_broadcast - to send message to all groups
/pin_broadcast - to send message as pin to all bot users.
/pin_grp_broadcast - to send message as pin to all groups.
/restart - to restart bot
/leave - to leave your bot from particular group
/users - to get all users details
/chats - to get all groups
/invite_link - to generate invite link
/index - to index bot accessible channels
/add_prm - to add new premium user
/rm_prm - to add remove premium user
/delreq - to delete join request in db (if change REQUEST_FORCE_SUB_CHANNELS using /set_req_fsub then must need use this command)
/add_fsub <channel_id> - Add channel to force subscribe
/remove_fsub <channel_id> - Remove channel from force subscribe
/add_reqsub <channel_id> - Add channel to request force subscribe
/remove_reqsub <channel_id> - Remove channel from request force subscribe
/list_fsub - List all force subscribe channels
/afindex - to customized indexing (start) (name) (end) (id)</b>"""
    

    COMMAND_TXT2 = """<b>Here is bot user commands 👇

/start - to check bot alive or not
/help - to learn how to search movies and series
/about - to know about bot
/myplan - to check my activated premium plan
/plan - to view premium plan details
/id - to view user id
/info - to view user info
/request - to request movies or series
/notified_count - Check Notified Count
/send_missing_notifications - send notification
/clear_notifications - Clear all notification records
/pending_notifications - Show pending series notifications in queue</b>"""

    # Add to Script.py
    FSUB_COMMANDS_TXT = """<b>Force Subscribe Commands:</b>

/add_fsub <channel_id> - Add channel to force subscribe
/remove_fsub <channel_id> - Remove channel from force subscribe
/add_reqsub <channel_id> - Add channel to request force subscribe
/remove_reqsub <channel_id> - Remove channel from request force subscribe
/list_fsub - List all force subscribe channels</b>"""

    SEARCH_TXT = """📚 <b><u>Search Guide:</u></b>

Hey, {}! Here's how to find your content:

🎬 <b><u>Movies:</u></b>
<b>Format:</b> [Movie Name] [Year] [Language] [Quality]
<b>Examples:</b>
  • <code>RRR 2022</code>
  • <code>Kalki 2024 1080p</code>
  • <code>Jawan 2023 Tamil</code>
  • <code>Kalki 2023 Tamil 1080p</code>

📺 <b><u>Series:</u></b>
<b>Format:</b> [Series Name] [Sxx][Exx] [Quality] [Language]
<b>Examples:</b>
  • <code>Stranger Things S02</code>
  • <code>Game of Thrones S03E05</code>
  • <code>Breaking Bad S01 1080p</code>

📱 <b><u>Recommended Players:</u></b>
  • <b>VLC</b> — All platforms
  • <b>MPV</b> — Android/Linux
  • <b>MX Player Pro</b> — Android"""

