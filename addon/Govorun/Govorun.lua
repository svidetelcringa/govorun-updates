local ADDON_NAME, ns = ...

local Gov = {}
ns.Gov = Gov

local DEFAULTS = {
    enabled = true,
    selfSpeak = true,
    say = true,
    yell = true,
    party = true,
    raid = false,
    raidLead = true,
    whisper = true,
    guild = false,
    onlyCyrillic = true,
    quietCapitalSay = true,
    subtitles = true,
    antiSpam = true,
    volume = 100,
    rate = 0,
    subtitleX = 0,
    subtitleY = 170,
    minimapAngle = 220,
}

local VOICE_META = {
    dwarf_female    = { desc = "SpokenRU Dwarf Female",     n = 6 },
    dwarf_male      = { desc = "SpokenRU Dwarf Male",       n = 6 },
    gnome_female    = { desc = "SpokenRU Gnome Female",     n = 6 },
    gnome_male      = { desc = "SpokenRU Gnome Male",       n = 6 },
    human_female    = { desc = "SpokenRU Human Female",     n = 6 },
    human_male      = { desc = "SpokenRU Human Male",       n = 6 },
    nightelf_female = { desc = "SpokenRU Night Elf Female", n = 6 },
    nightelf_male   = { desc = "SpokenRU Night Elf Male",   n = 6 },
    orc_female      = { desc = "SpokenRU Orc Female",       n = 8 },
    orc_male        = { desc = "SpokenRU Orc Male",         n = 8 },
    skyborne_female = { desc = "SpokenRU Skyborne Female",  n = 3 },
    skyborne_male   = { desc = "SpokenRU Skyborne Male",    n = 2 },
    tauren_female   = { desc = "SpokenRU Tauren Female",    n = 8 },
    tauren_male     = { desc = "SpokenRU Tauren Male",      n = 8 },
    troll_female    = { desc = "SpokenRU Troll Female",     n = 6 },
    troll_male      = { desc = "SpokenRU Troll Male",       n = 6 },
    undead_female   = { desc = "SpokenRU Undead Female",    n = 6 },
    undead_male     = { desc = "SpokenRU Undead Male",      n = 6 },
    leaders         = { desc = "SpokenRU Leader Voices",    n = 20 },
}

local NAMED_SLOTS = {
    leaders = {
        [0] = "Вариан",
        [1] = "Тирион",
        [2] = "Сильвана",
        [3] = "Гаррош",
        [4] = "Король-лич",
        [5] = "Смертокрыл",
        [6] = "Иллидан",
        [7] = "Кил'джеден",
        [8] = "Алекстраза",
        [9] = "Гул'дан",
        [10] = "Кел'Тузад",
        [11] = "Медив",
        [12] = "Н'Зот",
        [13] = "Дриада",
        [14] = "Хроми",
        [15] = "Дракон",
        [16] = "Банши",
        [17] = "Бес",
        [18] = "Хранитель",
        [19] = "Дриада WC3",
    },
}
ns.NAMED_SLOTS = NAMED_SLOTS

function Gov.GetNamedSlotLabel(vkey, slot)
    local tbl = vkey and NAMED_SLOTS[vkey]
    if tbl and slot ~= nil and tbl[slot] then
        return tbl[slot]
    end
    return nil
end

local RACE_MAP = {
    human = "human",
    dwarf = "dwarf",
    nightelf = "nightelf",
    gnome = "gnome",
    skyborne = "skyborne",
    highelf = "skyborne",
    bloodelf = "skyborne",
    orc = "orc",
    scourge = "undead",
    undead = "undead",
    tauren = "tauren",
    troll = "troll",
}

local RU_RACE_HINTS = {
    ["человек"] = { r = "human", s = 2 },
    ["human"] = { r = "human", s = 2 },
    ["дворф"] = { r = "dwarf", s = 2 },
    ["dwarf"] = { r = "dwarf", s = 2 },
    ["гном"] = { r = "gnome", s = 2 },
    ["gnome"] = { r = "gnome", s = 2 },
    ["ночной эльф"] = { r = "nightelf", s = 2 },
    ["ночная эльфийка"] = { r = "nightelf", s = 3 },
    ["night elf"] = { r = "nightelf", s = 2 },
    ["nightelf"] = { r = "nightelf", s = 2 },
    ["высший эльф"] = { r = "skyborne", s = 2 },
    ["высшая эльфийка"] = { r = "skyborne", s = 3 },
    ["эльф крови"] = { r = "skyborne", s = 2 },
    ["эльфийка крови"] = { r = "skyborne", s = 3 },
    ["небесный эльф"] = { r = "skyborne", s = 2 },
    ["небесная эльфийка"] = { r = "skyborne", s = 3 },
    ["high elf"] = { r = "skyborne", s = 2 },
    ["blood elf"] = { r = "skyborne", s = 2 },
    ["skyborne"] = { r = "skyborne", s = 2 },
    ["орк"] = { r = "orc", s = 2 },
    ["orc"] = { r = "orc", s = 2 },
    ["нежить"] = { r = "undead", s = 2 },
    ["undead"] = { r = "undead", s = 2 },
    ["scourge"] = { r = "undead", s = 2 },
    ["таурен"] = { r = "tauren", s = 2 },
    ["tauren"] = { r = "tauren", s = 2 },
    ["тролль"] = { r = "troll", s = 2 },
    ["troll"] = { r = "troll", s = 2 },
}

local voiceByKey = {}
local voiceCount = 0
local queue = {}
local isSpeaking = false
local currentPrio = 0
local speakTimer = nil
local subtitleFrame = nil
local subtitleHideTimer = nil
local lastSpokenBySender = {}
local lastSpokenText = {}
local lastSpeakerName = ""
local lastSpeakerBnKey = nil
local guildSet = {}
local recentSpoken = {}

local MAX_PLAYER_CACHE = 1500
local MAX_BUG_LOG = 30
local MAX_RECENT = 3

local function copyDefaults(dst, src)
    for k, v in pairs(src) do
        if dst[k] == nil then
            dst[k] = v
        end
    end
end

local function hashString(s)
    local h = 5381
    for i = 1, #s do
        h = (h * 33 + string.byte(s, i)) % 2147483647
    end
    return h
end

local function stripRealm(name)
    if type(name) ~= "string" then return "" end
    local short = name:match("^([^%-]+)")
    return short or name
end

-- UTF-8 safe lowercase for ASCII + Cyrillic (WoW Lua 5.1 string.lower leaves Cyrillic uppercase!)
local function utf8Lower(s)
    if type(s) ~= "string" then return "" end
    s = string.lower(s)
    local out = {}
    local i, len = 1, #s
    while i <= len do
        local b1 = string.byte(s, i)
        if b1 == 208 and i < len then
            local b2 = string.byte(s, i + 1)
            if b2 >= 144 and b2 <= 159 then -- А..П (D0 90..9F -> D0 B0..BF)
                out[#out + 1] = string.char(208, b2 + 32)
            elseif b2 >= 160 and b2 <= 175 then -- Р..Я (D0 A0..AF -> D1 80..8F)
                out[#out + 1] = string.char(209, b2 - 32)
            elseif b2 == 129 then -- Ё (D0 81 -> D1 91)
                out[#out + 1] = string.char(209, 145)
            else
                out[#out + 1] = string.char(b1, b2)
            end
            i = i + 2
        else
            out[#out + 1] = string.char(b1)
            i = i + 1
        end
    end
    return table.concat(out)
end

local function mostlyCyrillic(text)
    if type(text) ~= "string" then return false end
    local _, cyr = text:gsub("[\208\209][\128-\191]", "")
    local _, lat = text:gsub("[A-Za-z]", "")
    return cyr >= 1 and (cyr * 2 >= lat)
end

local function cleanText(text)
    if type(text) ~= "string" then return "" end
    local s = text
    s = s:gsub("|c%x%x%x%x%x%x%x%x", "")
    s = s:gsub("|r", "")
    s = s:gsub("|H.-|h(.-)|h", "%1")
    s = s:gsub("|T.-|t", " ")
    s = s:gsub("|A.-|a", " ")
    s = s:gsub("{rt%d+}", " ")
    s = s:gsub("{[^}]+}", " ")
    s = s:gsub("[%[%]]", " ")
    s = s:gsub("%s+", " ")
    s = s:gsub("^%s+", ""):gsub("%s+$", "")
    if #s > 360 then
        s = s:sub(1, 360)
    end
    return s
end

-- Split only very long messages on sentence boundaries so multi-sentence chat flows without pauses
local function splitSentences(text)
    if #text <= 170 then return { text } end
    local parts = {}
    local buf = ""
    for chunk in string.gmatch(text .. " ", "([^%.%!%?]+[%.%!%?%s]*)") do
        chunk = chunk:gsub("^%s+", ""):gsub("%s+$", "")
        if chunk ~= "" then
            if #buf + #chunk + 1 <= 170 then
                buf = (buf == "") and chunk or (buf .. " " .. chunk)
            else
                if buf ~= "" then parts[#parts + 1] = buf end
                buf = chunk
            end
        end
    end
    if buf ~= "" then parts[#parts + 1] = buf end
    if #parts > 3 then
        return { parts[1], parts[2], parts[3] }
    end
    return #parts > 0 and parts or { text }
end

local function ensureCacheTables()
    if type(GovorunDB) ~= "table" then GovorunDB = {} end
    if type(GovorunDB.playerCache) ~= "table" then GovorunDB.playerCache = {} end
    if type(GovorunDB.bugLog) ~= "table" then GovorunDB.bugLog = {} end
    if type(GovorunDB.voiceOverrides) ~= "table" then GovorunDB.voiceOverrides = {} end
    if type(GovorunDB.syncedVoices) ~= "table" then GovorunDB.syncedVoices = {} end
    if type(GovorunDB.mutedPlayers) ~= "table" then GovorunDB.mutedPlayers = {} end
end

local function normalizeSavedKeys()
    ensureCacheTables()
    local ovNew = {}
    for k, v in pairs(GovorunDB.voiceOverrides) do
        ovNew[utf8Lower(stripRealm(k))] = v
    end
    GovorunDB.voiceOverrides = ovNew
    local muNew = {}
    for k, v in pairs(GovorunDB.mutedPlayers) do
        if v then muNew[utf8Lower(stripRealm(k))] = true end
    end
    GovorunDB.mutedPlayers = muNew
end

function Gov.IsMuted(name, aliases)
    if not (GovorunDB and GovorunDB.mutedPlayers) then return false end
    if name and name ~= "" and GovorunDB.mutedPlayers[utf8Lower(stripRealm(name))] then
        return true
    end
    if type(aliases) == "table" then
        for _, a in ipairs(aliases) do
            if a and a ~= "" and GovorunDB.mutedPlayers[utf8Lower(stripRealm(a))] then
                return true
            end
        end
    end
    return false
end

function Gov.MutePlayer(name)
    ensureCacheTables()
    local s = stripRealm(name or "")
    if s == "" then return false end
    GovorunDB.mutedPlayers[utf8Lower(s)] = true
    DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r игрок %s заглушён.", s))
    return true
end

function Gov.UnmutePlayer(name)
    ensureCacheTables()
    local s = stripRealm(name or "")
    if s == "" then return false end
    GovorunDB.mutedPlayers[utf8Lower(s)] = nil
    DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r игрок %s разглушён.", s))
    return true
end

function Gov.GetLastSpeaker()
    return lastSpeakerName or ""
end

function Gov.GetVoiceSlots(vkey)
    local m = vkey and VOICE_META[string.lower(vkey)]
    return (m and m.n) or 1
end

local previewSeq = 0

function Gov.PreviewVoice(vkey, optSlot)
    local lk = string.lower(vkey or "")
    if not VOICE_META[lk] or lk == "reset" then return false end
    if voiceCount == 0 or voiceByKey[lk] == nil then
        Gov.ScanVoices()
    end
    if voiceByKey[lk] == nil then
        DEFAULT_CHAT_FRAME:AddMessage("|cfffbbf24Говорун:|r голос не найден (" .. lk .. ") — нажми /gov diag")
        return false
    end
    local slot = tonumber(optSlot) or 0
    local maxN = VOICE_META[lk].n or 1
    if slot < 0 or slot >= maxN then slot = 0 end

    previewSeq = previewSeq + 1
    local mySeq = previewSeq
    local wasSpeaking = isSpeaking

    queue = {}
    isSpeaking = false
    currentPrio = 0
    if speakTimer then
        speakTimer:Cancel()
        speakTimer = nil
    end

    if wasSpeaking then
        if C_VoiceChat and C_VoiceChat.StopSpeakingText then
            pcall(C_VoiceChat.StopSpeakingText)
        end
        if subtitleFrame then subtitleFrame:Hide() end
        C_Timer.After(0.18, function()
            if mySeq ~= previewSeq then return end
            Gov.Enqueue("Образец", nil, "Привет! Вот так звучит этот голос в игре.", lk, slot, true, "party")
        end)
    else
        Gov.Enqueue("Образец", nil, "Привет! Вот так звучит этот голос в игре.", lk, slot, true, "party")
    end
    return true
end

function Gov.GetOverrideFor(name)
    if not name or name == "" or not (GovorunDB and GovorunDB.voiceOverrides) then return nil, nil end
    local raw = GovorunDB.voiceOverrides[utf8Lower(stripRealm(name))]
    if not raw then return nil, nil end
    local ok, os = raw:match("^([^:]+):(%d+)$")
    if ok then return ok, tonumber(os) end
    return raw, nil
end

function Gov.GetOverridesText(labelMap)
    if not (GovorunDB and GovorunDB.voiceOverrides) then return "пока пусто" end
    local parts = {}
    local myName = UnitName("player")
    local hasSelfByName = myName and GovorunDB.voiceOverrides[utf8Lower(stripRealm(myName))] ~= nil
    for k, v in pairs(GovorunDB.voiceOverrides) do
        if k == "__self__" and hasSelfByName then
            -- skip duplicate display when character name is already shown
        else
            local disp = (k == "__self__") and "Я" or k
            local vk, vs = v:match("^([^:]+):(%d+)$")
            if not vk then vk = v end
            local lbl = (labelMap and labelMap[vk]) or vk
            local named = Gov.GetNamedSlotLabel(vk, vs and tonumber(vs) or nil)
            if named then
                parts[#parts + 1] = string.format("%s → %s", disp, named)
            elseif vs then
                parts[#parts + 1] = string.format("%s → %s #%d", disp, lbl, tonumber(vs) + 1)
            else
                parts[#parts + 1] = string.format("%s → %s", disp, lbl)
            end
        end
    end
    table.sort(parts)
    if #parts == 0 then return "пока пусто" end
    if #parts > 4 then
        return table.concat({ parts[1], parts[2], parts[3], parts[4] }, ", ") .. string.format(" (+%d)", #parts - 4)
    end
    return table.concat(parts, ", ")
end

local function collectMatchingBNetKeys(targetLower)
    local keys = {}
    if not (C_BattleNet and C_BattleNet.GetNumFriends and C_BattleNet.GetFriendAccountInfo) then
        return keys
    end
    local okN, num = pcall(C_BattleNet.GetNumFriends)
    if not okN or not num or num <= 0 then return keys end
    for i = 1, num do
        local ok, info = pcall(C_BattleNet.GetFriendAccountInfo, i)
        if ok and type(info) == "table" then
            local matched = false
            if type(info.accountName) == "string" and utf8Lower(stripRealm(info.accountName)) == targetLower then
                matched = true
            end
            if not matched and type(info.battleTag) == "string" then
                local bt = info.battleTag:match("^([^#]+)")
                if bt and utf8Lower(bt) == targetLower then matched = true end
            end
            if not matched and type(info.note) == "string" and utf8Lower(info.note) == targetLower then
                matched = true
            end
            local ga = info.gameAccountInfo
            if not matched and type(ga) == "table" and type(ga.characterName) == "string" then
                if utf8Lower(stripRealm(ga.characterName)) == targetLower then
                    matched = true
                end
            end
            if matched then
                if info.bnetAccountID then
                    keys[#keys + 1] = "bn:" .. tostring(info.bnetAccountID)
                end
                if type(ga) == "table" and type(ga.characterName) == "string" and ga.characterName ~= "" then
                    keys[#keys + 1] = utf8Lower(stripRealm(ga.characterName))
                end
                if type(info.accountName) == "string" and info.accountName ~= "" then
                    keys[#keys + 1] = utf8Lower(stripRealm(info.accountName))
                end
            end
        end
    end
    return keys
end

local function getLockedVoice(tkey, isSelf)
    if not (ns.LOCKED_VOICES and type(ns.LOCKED_VOICES) == "table") then return nil end
    if tkey and tkey ~= "" and ns.LOCKED_VOICES[tkey] then
        return ns.LOCKED_VOICES[tkey]
    end
    if isSelf then
        local myName = UnitName("player")
        if myName and myName ~= "" and ns.LOCKED_VOICES[utf8Lower(stripRealm(myName))] then
            return ns.LOCKED_VOICES[utf8Lower(stripRealm(myName))]
        end
    end
    return nil
end

local DEFAULT_PRESET_VOICES = {
    ["королева бимбо"] = "gnome_female:2",
    ["королева"] = "gnome_female:2",
    ["мила"] = "gnome_female:2",
    ["хол"] = "leaders:12",
    ["хол глори"] = "leaders:12",
    ["баронесса круэлла"] = "nightelf_female:3",
    ["баронесса"] = "nightelf_female:3",
}

local function getPresetVoice(tkey)
    if not tkey or tkey == "" then return nil end
    if ns.PRESET_VOICES and type(ns.PRESET_VOICES) == "table" and ns.PRESET_VOICES[tkey] then
        return ns.PRESET_VOICES[tkey]
    end
    return DEFAULT_PRESET_VOICES[tkey]
end

local function parseVoiceSpec(raw)
    if type(raw) ~= "string" or raw == "" then return nil, nil end
    local vk, vs = raw:match("^([^:]+):(%d+)$")
    if vk then return vk, tonumber(vs) end
    return raw, nil
end

local SYNC_PREFIX = "GOVORUN"
local lastBroadcastAt = 0
local lastRequestAt = 0

local function isAuthorHolKey(k)
    return k == "хол" or k == "хол глори"
end

local function isValidVoiceSpec(spec)
    if type(spec) ~= "string" or spec == "" then return false end
    local vk, vs = spec:match("^([a-z0-9_]+):(%d+)$")
    if vk then
        local meta = VOICE_META[vk]
        local sn = tonumber(vs)
        return meta ~= nil and sn ~= nil and sn >= 0 and sn < (meta.n or 1)
    end
    return VOICE_META[spec] ~= nil
end

local function getMySelfVoiceSpec()
    ensureCacheTables()
    local myName = UnitName("player")
    local myLower = myName and utf8Lower(stripRealm(myName)) or nil
    local raw = GovorunDB.voiceOverrides["__self__"]
    if not raw and myLower then raw = GovorunDB.voiceOverrides[myLower] end
    if not raw and myLower then raw = getPresetVoice(myLower) end
    if raw and isValidVoiceSpec(raw) then
        return raw
    end
    return nil
end

local function broadcastMyVoice(targetWhisper)
    local spec = getMySelfVoiceSpec()
    if not spec then return end
    local now = GetTime()
    if not targetWhisper and (now - lastBroadcastAt) < 5.0 then return end
    lastBroadcastAt = now
    local payload = "V|" .. spec
    if C_ChatInfo and C_ChatInfo.SendAddonMessage then
        if targetWhisper and targetWhisper ~= "" then
            pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, payload, "WHISPER", targetWhisper)
        else
            if IsInRaid and IsInRaid() then
                pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, payload, "RAID")
            elseif IsInGroup and IsInGroup() then
                pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, payload, "PARTY")
            end
            if IsInGuild and IsInGuild() then
                pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, payload, "GUILD")
            end
        end
    end
    if not targetWhisper and BNSendGameData and C_BattleNet and C_BattleNet.GetNumFriends and C_BattleNet.GetFriendAccountInfo then
        local okN, num = pcall(C_BattleNet.GetNumFriends)
        if okN and num and num > 0 then
            for i = 1, num do
                local ok, info = pcall(C_BattleNet.GetFriendAccountInfo, i)
                local ga = ok and type(info) == "table" and info.gameAccountInfo or nil
                if ga and ga.isOnline and ga.gameAccountID and ga.clientProgram == "WoW" then
                    pcall(BNSendGameData, ga.gameAccountID, SYNC_PREFIX, payload)
                end
            end
        end
    end
end

local function requestGroupVoices()
    local now = GetTime()
    if (now - lastRequestAt) < 15.0 then return end
    lastRequestAt = now
    if C_ChatInfo and C_ChatInfo.SendAddonMessage then
        if IsInRaid and IsInRaid() then
            pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, "Q", "RAID")
        elseif IsInGroup and IsInGroup() then
            pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, "Q", "PARTY")
        end
        if IsInGuild and IsInGuild() then
            pcall(C_ChatInfo.SendAddonMessage, SYNC_PREFIX, "Q", "GUILD")
        end
    end
    if BNSendGameData and C_BattleNet and C_BattleNet.GetNumFriends and C_BattleNet.GetFriendAccountInfo then
        local okN, num = pcall(C_BattleNet.GetNumFriends)
        if okN and num and num > 0 then
            for i = 1, num do
                local ok, info = pcall(C_BattleNet.GetFriendAccountInfo, i)
                local ga = ok and type(info) == "table" and info.gameAccountInfo or nil
                if ga and ga.isOnline and ga.gameAccountID and ga.clientProgram == "WoW" then
                    pcall(BNSendGameData, ga.gameAccountID, SYNC_PREFIX, "Q")
                end
            end
        end
    end
end

local function storeSyncedVoice(sender, spec, extraAliases)
    if not isValidVoiceSpec(spec) then return end
    ensureCacheTables()
    local sk = sender and utf8Lower(stripRealm(sender)) or ""
    if sk ~= "" then
        GovorunDB.syncedVoices[sk] = spec
        if isAuthorHolKey(sk) then
            GovorunDB.syncedVoices["__author_hol__"] = spec
        end
        local firstWord = sk:match("^(%S+)%s+%S+")
        if firstWord then
            GovorunDB.syncedVoices[firstWord] = spec
            if isAuthorHolKey(firstWord) then
                GovorunDB.syncedVoices["__author_hol__"] = spec
            end
        end
    end
    if type(extraAliases) == "table" then
        for _, al in ipairs(extraAliases) do
            local ak = al and utf8Lower(stripRealm(al)) or ""
            if ak ~= "" then
                GovorunDB.syncedVoices[ak] = spec
                if isAuthorHolKey(ak) then
                    GovorunDB.syncedVoices["__author_hol__"] = spec
                end
            end
        end
    end
end

function Gov.SetVoiceOverride(targetName, vkey, optSlot)
    ensureCacheTables()
    local s = stripRealm(targetName or "")
    if s == "" then
        DEFAULT_CHAT_FRAME:AddMessage("|cfffbbf24Говорун:|r укажи имя игрока или нажми «Я» / «Цель» / «Последний».")
        return false
    end
    local lk = string.lower(vkey or "")
    local tkey = utf8Lower(s)
    local myName = UnitName("player")
    local isSelfTarget = (tkey == "я") or (myName and tkey == utf8Lower(stripRealm(myName)))
    if getLockedVoice(tkey, isSelfTarget) then
        DEFAULT_CHAT_FRAME:AddMessage("|cfffbbf24Говорун:|r этот голос утверждён свыше и не подлежит смене!")
        return false
    end
    local extraKeys = collectMatchingBNetKeys(tkey)
    if isSelfTarget then
        extraKeys[#extraKeys + 1] = "__self__"
        if myName and myName ~= "" then
            extraKeys[#extraKeys + 1] = utf8Lower(stripRealm(myName))
        end
    end
    -- Keep 1-word and 2-word RP name keys in sync in both directions
    local firstWord = tkey:match("^(%S+)%s+%S+")
    if firstWord then
        if GovorunDB.voiceOverrides[firstWord] ~= nil then
            extraKeys[#extraKeys + 1] = firstWord
        end
    else
        for okKey, _ in pairs(GovorunDB.voiceOverrides) do
            if type(okKey) == "string" and okKey:match("^(%S+)%s+%S+") == tkey then
                extraKeys[#extraKeys + 1] = okKey
            end
        end
    end
    if lastSpeakerBnKey and lastSpeakerName ~= "" and utf8Lower(lastSpeakerName) == tkey then
        extraKeys[#extraKeys + 1] = utf8Lower(lastSpeakerBnKey)
    end
    local function applyVal(val)
        GovorunDB.voiceOverrides[tkey] = val
        for _, ek in ipairs(extraKeys) do
            GovorunDB.voiceOverrides[ek] = val
        end
    end
    if lk == "reset" or lk == "сброс" or lk == "" then
        applyVal(nil)
        DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r голос для %s сброшен.", s))
        if isSelfTarget then broadcastMyVoice() end
        return true
    end
    local meta = VOICE_META[lk]
    if not meta then
        DEFAULT_CHAT_FRAME:AddMessage(string.format("|cfffbbf24Говорун:|r неизвестный голос '%s'.", tostring(vkey)))
        return false
    end
    if optSlot ~= nil then
        local sn = math.floor(tonumber(optSlot) or 0)
        if sn >= 0 and sn < (meta.n or 1) then
            applyVal(lk .. ":" .. tostring(sn))
            local named = Gov.GetNamedSlotLabel(lk, sn)
            if named then
                DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r для %s сохранён голос %s.", s, named))
            else
                DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r для %s сохранён голос %s (#%d).", s, lk, sn + 1))
            end
            if isSelfTarget then broadcastMyVoice() end
            return true
        end
    end
    applyVal(lk)
    DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r для %s сохранён голос %s (авто).", s, lk))
    if isSelfTarget then broadcastMyVoice() end
    return true
end

function Gov.SaveBugReport()
    ensureCacheTables()
    if #recentSpoken == 0 then
        DEFAULT_CHAT_FRAME:AddMessage("|cff38bdf8Говорун:|r пока нечего записывать — не было реплик.")
        return false
    end
    local snap = {}
    for i = 1, #recentSpoken do
        local e = recentSpoken[i]
        snap[i] = {
            ts = e.ts,
            author = e.author,
            channel = e.channel,
            voiceKey = e.voiceKey,
            slot = e.slot,
            rawText = e.rawText,
            cleanText = e.cleanText,
        }
    end
    GovorunDB.bugLog[#GovorunDB.bugLog + 1] = snap
    while #GovorunDB.bugLog > MAX_BUG_LOG do
        table.remove(GovorunDB.bugLog, 1)
    end
    local last = snap[#snap]
    DEFAULT_CHAT_FRAME:AddMessage(string.format(
        "|cff38bdf8Говорун:|r записано %d репл. в bugLog (#%d): %s#%d — «%s»",
        #snap, #GovorunDB.bugLog, tostring(last.voiceKey), tonumber(last.slot) or 0, tostring(last.cleanText)
    ))
    return true
end

local function storePlayerCache(shortName, raceToken, sexNum, classFile)
    if not shortName or shortName == "" or not raceToken or not sexNum then return end
    ensureCacheTables()
    local cache = GovorunDB.playerCache
    local existing = cache[shortName]
    if existing then
        existing.r = raceToken
        existing.s = sexNum
        if classFile then existing.c = classFile end
        return
    end
    local count = 0
    local oldestKey
    for k in pairs(cache) do
        count = count + 1
        if not oldestKey then oldestKey = k end
    end
    if count >= MAX_PLAYER_CACHE and oldestKey then
        cache[oldestKey] = nil
    end
    cache[shortName] = { r = raceToken, s = sexNum, c = classFile }
end

local function cacheUnit(unit)
    if not unit or not UnitExists(unit) or not UnitIsPlayer(unit) then return end
    local name = UnitName(unit)
    if not name then return end
    local shortName = stripRealm(name)
    local _, raceToken = UnitRace(unit)
    local sexNum = UnitSex(unit)
    local _, classFile = UnitClass(unit)
    storePlayerCache(shortName, raceToken, sexNum, classFile)
end

local function cacheFromGuid(shortName, guid)
    if not shortName or shortName == "" or not guid or guid == "" or not GetPlayerInfoByGUID then return end
    local _, classFile, _, raceToken, sexNum = GetPlayerInfoByGUID(guid)
    if raceToken and sexNum then
        storePlayerCache(shortName, raceToken, sexNum, classFile)
    end
end

local function refreshGuildSet()
    guildSet = {}
    if not IsInGuild or not IsInGuild() or not GetNumGuildMembers then return end
    local num = GetNumGuildMembers() or 0
    for i = 1, num do
        local name = GetGuildRosterInfo(i)
        if name then
            guildSet[stripRealm(name)] = true
        end
    end
end

local function resolveBNetSender(bnSenderID, presenceName)
    local bnCacheKey = bnSenderID and ("bn:" .. tostring(bnSenderID)) or nil
    local displayName = stripRealm(presenceName)
    local playerGuid = nil
    local aliases = {}
    local function addAlias(a)
        if type(a) == "string" and a ~= "" and not a:find("|K") then
            aliases[#aliases + 1] = stripRealm(a)
        end
    end
    addAlias(presenceName)
    addAlias(bnCacheKey)

    if C_BattleNet and C_BattleNet.GetAccountInfoByID and bnSenderID then
        local ok, info = pcall(C_BattleNet.GetAccountInfoByID, bnSenderID)
        if ok and type(info) == "table" then
            addAlias(info.accountName)
            if type(info.battleTag) == "string" and info.battleTag ~= "" then
                addAlias(info.battleTag:match("^([^#]+)"))
            end
            local ga = info.gameAccountInfo
            local charName = (type(ga) == "table" and ga.characterName and ga.characterName ~= "") and stripRealm(ga.characterName) or nil
            addAlias(charName)
            if charName then
                displayName = charName
            elseif info.accountName and info.accountName ~= "" then
                displayName = stripRealm(info.accountName)
            end
            if type(ga) == "table" then
                if ga.playerGuid and ga.playerGuid ~= "" then
                    playerGuid = ga.playerGuid
                    if GetPlayerInfoByGUID then
                        local _, classFile, _, raceToken, sexNum = GetPlayerInfoByGUID(playerGuid)
                        if raceToken and sexNum then
                            if charName then storePlayerCache(charName, raceToken, sexNum, classFile) end
                            if bnCacheKey then storePlayerCache(bnCacheKey, raceToken, sexNum, classFile) end
                            if presenceName and presenceName ~= "" and not presenceName:find("|K") then
                                storePlayerCache(stripRealm(presenceName), raceToken, sexNum, classFile)
                            end
                        end
                    end
                elseif charName and GovorunDB and GovorunDB.playerCache and GovorunDB.playerCache[charName] then
                    local rec = GovorunDB.playerCache[charName]
                    if bnCacheKey then storePlayerCache(bnCacheKey, rec.r, rec.s, rec.c) end
                elseif ga.raceName and ga.raceName ~= "" then
                    local hint = RU_RACE_HINTS[utf8Lower(ga.raceName)]
                    if hint then
                        if charName then storePlayerCache(charName, hint.r, hint.s, nil) end
                        if bnCacheKey then storePlayerCache(bnCacheKey, hint.r, hint.s, nil) end
                    end
                end
            end
        end
    end

    return displayName, playerGuid, bnCacheKey, aliases
end

local function isKnownPlayer(shortName, guid)
    if not shortName or shortName == "" then return false end
    local myName = UnitName("player")
    if myName and shortName == myName then return true end
    if UnitInParty and UnitInParty(shortName) then return true end
    if UnitInRaid and UnitInRaid(shortName) then return true end
    if guildSet[shortName] then return true end
    if C_FriendList and C_FriendList.IsFriend and guid and guid ~= "" then
        local ok, isFr = pcall(C_FriendList.IsFriend, guid)
        if ok and isFr then return true end
    end
    return false
end

local function pushRecentSpoken(entry)
    recentSpoken[#recentSpoken + 1] = entry
    while #recentSpoken > MAX_RECENT do
        table.remove(recentSpoken, 1)
    end
end

function Gov.ScanVoices()
    voiceByKey = {}
    voiceCount = 0
    if not (C_VoiceChat and C_VoiceChat.GetTtsVoices) then
        return 0
    end
    local ok, list = pcall(C_VoiceChat.GetTtsVoices)
    if not ok or type(list) ~= "table" then
        return 0
    end
    local byDesc = {}
    for _, v in ipairs(list) do
        if v and v.voiceID and v.name then
            byDesc[v.name] = v.voiceID
        end
    end
    for key, meta in pairs(VOICE_META) do
        local id = byDesc[meta.desc]
        if id ~= nil then
            voiceByKey[key] = id
            voiceCount = voiceCount + 1
        end
    end
    return voiceCount
end

function Gov.GetVoiceCount()
    return voiceCount
end

local function getClassColorHex(guid, isSelf, shortName, altCacheKey)
    local classFile
    if isSelf then
        local _, c = UnitClass("player")
        classFile = c
    elseif guid and guid ~= "" and GetPlayerInfoByGUID then
        local _, c = GetPlayerInfoByGUID(guid)
        classFile = c
    end
    if not classFile and GovorunDB and GovorunDB.playerCache then
        local rec = (shortName and GovorunDB.playerCache[shortName]) or (altCacheKey and GovorunDB.playerCache[altCacheKey])
        if rec then classFile = rec.c end
    end
    if classFile and RAID_CLASS_COLORS and RAID_CLASS_COLORS[classFile] then
        local col = RAID_CLASS_COLORS[classFile]
        return string.format("%02x%02x%02x", math.floor(col.r * 255), math.floor(col.g * 255), math.floor(col.b * 255))
    end
    return "38bdf8"
end

local function resolveVoiceForSender(author, guid, altCacheKey, aliases)
    local shortName = stripRealm(author)
    local raceToken, sexNum
    local myName = UnitName("player")
    local isSelf = (shortName ~= "" and myName and shortName == myName)

    -- Priority: 1) Author live sync (__author_hol__), 2) LOCKED_VOICES, 3) voiceOverrides, 4) syncedVoices, 5) PRESET_VOICES, 6) auto
    local rawOv = nil
    local ovSource = nil
    local candKeys = {}
    if shortName ~= "" then candKeys[#candKeys + 1] = utf8Lower(shortName) end
    if author and author ~= "" then candKeys[#candKeys + 1] = utf8Lower(author) end
    if altCacheKey then candKeys[#candKeys + 1] = utf8Lower(altCacheKey) end
    if type(aliases) == "table" then
        for _, a in ipairs(aliases) do
            if a and a ~= "" then candKeys[#candKeys + 1] = utf8Lower(stripRealm(a)) end
        end
    end
    if not rawOv and not isSelf and GovorunDB and GovorunDB.syncedVoices and GovorunDB.syncedVoices["__author_hol__"] then
        for _, ck in ipairs(candKeys) do
            if isAuthorHolKey(ck) then
                rawOv = GovorunDB.syncedVoices["__author_hol__"]
                ovSource = "synced"
                break
            end
        end
    end
    for _, ck in ipairs(candKeys) do
        local lv = getLockedVoice(ck, isSelf)
        if lv then rawOv = lv; ovSource = "locked"; break end
    end
    if not rawOv and isSelf then
        local lv = getLockedVoice("__self__", true)
        if lv then rawOv = lv; ovSource = "locked" end
    end
    if not rawOv and GovorunDB and GovorunDB.voiceOverrides then
        for _, ck in ipairs(candKeys) do
            if GovorunDB.voiceOverrides[ck] then
                rawOv = GovorunDB.voiceOverrides[ck]
                ovSource = "override"
                break
            end
        end
        if not rawOv and isSelf then
            rawOv = GovorunDB.voiceOverrides["__self__"]
            if rawOv then ovSource = "override" end
        end
    end
    if not rawOv and GovorunDB and GovorunDB.syncedVoices then
        for _, ck in ipairs(candKeys) do
            if GovorunDB.syncedVoices[ck] then
                rawOv = GovorunDB.syncedVoices[ck]
                ovSource = "synced"
                break
            end
        end
    end
    if not rawOv then
        for _, ck in ipairs(candKeys) do
            local pv = getPresetVoice(ck)
            if pv then rawOv = pv; ovSource = "preset"; break end
        end
    end
    if rawOv then
        local ovKey, ovSlotNum = parseVoiceSpec(rawOv)
        if ovKey and VOICE_META[ovKey] and voiceByKey[ovKey] ~= nil then
            local ovMeta = VOICE_META[ovKey]
            local maxN = ovMeta.n or 1
            local ovSlot = (maxN > 1) and (hashString(shortName ~= "" and shortName or ovKey) % maxN) or 0
            if ovSlotNum and ovSlotNum >= 0 and ovSlotNum < maxN then
                ovSlot = ovSlotNum
            end
            return voiceByKey[ovKey], ovKey, ovSlot, isSelf
        end
    end

    if isSelf then
        local _, er = UnitRace("player")
        raceToken = er
        sexNum = UnitSex("player")
    elseif guid and guid ~= "" and GetPlayerInfoByGUID then
        local _, classFile, _, er, sex = GetPlayerInfoByGUID(guid)
        raceToken = er
        sexNum = sex
        if raceToken and sexNum then
            storePlayerCache(shortName, raceToken, sexNum, classFile)
            if altCacheKey then storePlayerCache(altCacheKey, raceToken, sexNum, classFile) end
        end
    end

    if (not raceToken or not sexNum) and GovorunDB and GovorunDB.playerCache then
        local rec = (shortName ~= "" and GovorunDB.playerCache[shortName]) or (altCacheKey and GovorunDB.playerCache[altCacheKey])
        if rec then
            raceToken = raceToken or rec.r
            sexNum = sexNum or rec.s
        end
    end

    local mapped = raceToken and RACE_MAP[string.lower(raceToken)] or nil
    if not mapped then
        local pool = { "human", "orc", "dwarf", "nightelf", "tauren", "undead", "troll", "gnome" }
        mapped = pool[(hashString(shortName) % #pool) + 1]
    end
    local gender = (sexNum == 3) and "female" or "male"
    local key = mapped .. "_" .. gender
    local meta = VOICE_META[key]
    local vid = voiceByKey[key]
    if vid == nil then
        key = "orc_male"
        meta = VOICE_META[key]
        vid = voiceByKey[key]
    end
    local slot = 0
    if meta and meta.n and meta.n > 1 then
        slot = hashString(shortName ~= "" and shortName or "player") % meta.n
    end
    return vid, key, slot, isSelf
end

function Gov.DescribePlayerVoice(name)
    local s = stripRealm(name or "")
    if s == "" then return nil, nil, nil end
    local tkey = utf8Lower(s)
    local myName = UnitName("player")
    local isSelf = (tkey == "я") or (myName and tkey == utf8Lower(stripRealm(myName)))
    local lookupName = isSelf and (myName or s) or s
    if not isSelf and isAuthorHolKey(tkey) and GovorunDB and GovorunDB.syncedVoices and GovorunDB.syncedVoices["__author_hol__"] then
        local vk, vs = parseVoiceSpec(GovorunDB.syncedVoices["__author_hol__"])
        return vk, vs, "синхрон."
    end
    local lk = getLockedVoice(tkey, isSelf)
    if lk then
        local vk, vs = parseVoiceSpec(lk)
        return vk, vs, "закреплён"
    end
    if GovorunDB and GovorunDB.voiceOverrides then
        local ov = GovorunDB.voiceOverrides[tkey] or (isSelf and GovorunDB.voiceOverrides["__self__"])
        if ov then
            local vk, vs = parseVoiceSpec(ov)
            return vk, vs, "назначен"
        end
    end
    if GovorunDB and GovorunDB.syncedVoices and GovorunDB.syncedVoices[tkey] then
        local vk, vs = parseVoiceSpec(GovorunDB.syncedVoices[tkey])
        return vk, vs, "синхрон."
    end
    local pv = getPresetVoice(tkey)
    if pv then
        local vk, vs = parseVoiceSpec(pv)
        return vk, vs, "пресет"
    end
    local _, vk, vs = resolveVoiceForSender(lookupName, isSelf and UnitGUID("player") or nil)
    return vk, vs, "авто"
end

local function ensureSubtitleFrame()
    if subtitleFrame then return subtitleFrame end
    local f = CreateFrame("Frame", "GovorunSubtitleFrame", UIParent, "BackdropTemplate")
    f:SetSize(480, 54)
    f:SetPoint("BOTTOM", UIParent, "BOTTOM", ns.db.subtitleX or 0, ns.db.subtitleY or 170)
    f:SetBackdrop({
        bgFile = "Interface\\Buttons\\WHITE8x8",
        edgeFile = "Interface\\Buttons\\WHITE8x8",
        edgeSize = 1,
    })
    f:SetBackdropColor(0.05, 0.06, 0.08, 0.84)
    f:SetBackdropBorderColor(0.22, 0.74, 0.97, 0.35)
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", function(self) self:StartMoving() end)
    f:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local _, _, _, x, y = self:GetPoint(1)
        ns.db.subtitleX = math.floor((x or 0) + 0.5)
        ns.db.subtitleY = math.floor((y or 170) + 0.5)
    end)

    local nameText = f:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    nameText:SetPoint("TOPLEFT", f, "TOPLEFT", 12, -8)
    f.nameText = nameText

    local bodyText = f:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    bodyText:SetPoint("TOPLEFT", nameText, "BOTTOMLEFT", 0, -4)
    bodyText:SetPoint("RIGHT", f, "RIGHT", -12, 0)
    bodyText:SetJustifyH("LEFT")
    bodyText:SetWordWrap(true)
    f.bodyText = bodyText

    f:Hide()
    subtitleFrame = f
    return f
end

local function showSubtitle(coloredName, text)
    if not ns.db.subtitles then return end
    local f = ensureSubtitleFrame()
    f.nameText:SetText(coloredName or "Говорун")
    f.bodyText:SetText(text or "")
    f:Show()
    if subtitleHideTimer then
        subtitleHideTimer:Cancel()
        subtitleHideTimer = nil
    end
end

local function hideSubtitleDelayed(sec)
    if subtitleHideTimer then
        subtitleHideTimer:Cancel()
    end
    subtitleHideTimer = C_Timer.NewTimer(sec or 1.2, function()
        if subtitleFrame then subtitleFrame:Hide() end
        subtitleHideTimer = nil
    end)
end

local function popHighestPriority()
    if #queue == 0 then return nil end
    local bestIdx = 1
    local bestPrio = queue[1].prio or 0
    for i = 2, #queue do
        local p = queue[i].prio or 0
        if p > bestPrio then
            bestPrio = p
            bestIdx = i
        end
    end
    return table.remove(queue, bestIdx)
end

local function playNext()
    if isSpeaking then return end
    if #queue == 0 then return end
    local item = popHighestPriority()
    if not item or item.voiceID == nil then
        playNext()
        return
    end
    if not (C_VoiceChat and C_VoiceChat.SpeakText) then
        return
    end

    isSpeaking = true
    currentPrio = item.prio or 0
    if item.author and item.author ~= "" and item.author ~= "Игрок" and item.author ~= "Образец" then
        lastSpeakerName = item.author
        lastSpeakerBnKey = item.bnKey or nil
    end
    local payload = string.format("{sp:%d}%s", item.slot or 0, item.text)
    local vol = tonumber(ns.db.volume) or 100
    local rate = tonumber(ns.db.rate) or 0
    showSubtitle(item.speakerLabel, item.text)

    pushRecentSpoken({
        ts = date and date("%H:%M:%S") or tostring(math.floor(GetTime())),
        author = item.author or "?",
        channel = item.channel or "?",
        voiceKey = item.voiceKey or "?",
        slot = item.slot or 0,
        rawText = item.rawText or item.text,
        cleanText = item.text,
    })

    local ok, err = pcall(C_VoiceChat.SpeakText, item.voiceID, payload, rate, vol, true)
    if not ok then
        DEFAULT_CHAT_FRAME:AddMessage("|cfffbbf24Говорун:|r ошибка SpeakText: " .. tostring(err))
        isSpeaking = false
        currentPrio = 0
        hideSubtitleDelayed(0.6)
        playNext()
        return
    end

    local est = math.max(9.0, math.min(24.0, (#item.text / 6.0) + 6.0))
    if speakTimer then speakTimer:Cancel() end
    speakTimer = C_Timer.NewTimer(est, function()
        if isSpeaking then
            isSpeaking = false
            currentPrio = 0
            hideSubtitleDelayed(0.8)
            playNext()
        end
    end)
end

local PRIORITY = { whisper = 3, raidLead = 3, party = 2, guild = 2, self = 1, raid = 1, yell = 0, say = 0 }

function Gov.Enqueue(author, guid, rawText, forceVoiceKey, forceSlot, ignoreFilters, channelKey, altCacheKey, aliases)
    if not ignoreFilters and not ns.db.enabled then return end
    local text = cleanText(rawText)
    if text == "" then return end
    if not ignoreFilters and ns.db.onlyCyrillic and not mostlyCyrillic(text) then return end

    local shortName = stripRealm(author)
    if not ignoreFilters and Gov.IsMuted(shortName, aliases) then return end
    local prio = PRIORITY[channelKey or "say"] or 0

    -- Anti-duplicate (10s window) & trade-spam wall filter in /say and /yell
    if not ignoreFilters then
        local now = GetTime()
        local normTxt = utf8Lower(text)
        local prevT = lastSpokenText[normTxt]
        if prevT and (now - prevT) < 10.0 then
            return
        end
        lastSpokenText[normTxt] = now
        if ns.db.antiSpam and (channelKey == "say" or channelKey == "yell") then
            local myName = UnitName("player")
            if not (myName and shortName == myName) then
                if #text > 180 or normTxt:find("продам") or normTxt:find("куплю") or normTxt:find("%f[%a]втб%f[%A]") or normTxt:find("%f[%a]втс%f[%A]") or normTxt:find("%f[%a]wtb%f[%A]") or normTxt:find("%f[%a]wts%f[%A]") then
                    return
                end
            end
        end
    end

    -- Quiet capitals: in resting zones (/say and /yell), only voice self / party / raid / guild / friends
    if not ignoreFilters and ns.db.quietCapitalSay and (channelKey == "say" or channelKey == "yell") then
        if IsResting and IsResting() and not isKnownPlayer(shortName, guid) then
            return
        end
    end

    -- Anti-spam per-sender cooldown in crowded /say & /yell (whispers/party/raidLead bypass)
    if not ignoreFilters and ns.db.antiSpam and (channelKey == "say" or channelKey == "yell") and shortName ~= "" then
        local now = GetTime()
        local last = lastSpokenBySender[shortName]
        if last and (now - last) < 3.0 then
            return
        end
        lastSpokenBySender[shortName] = now
    end

    if voiceCount == 0 then
        Gov.ScanVoices()
    end
    if voiceCount == 0 then
        return
    end

    local vid, key, slot, isSelf
    if forceVoiceKey and voiceByKey[forceVoiceKey] ~= nil then
        vid = voiceByKey[forceVoiceKey]
        key = forceVoiceKey
        slot = forceSlot or 0
        isSelf = false
    else
        vid, key, slot, isSelf = resolveVoiceForSender(author, guid, altCacheKey, aliases)
    end
    if isSelf and (channelKey == "say" or channelKey == "yell") then
        prio = PRIORITY.self
    end

    local hex = getClassColorHex(guid, isSelf, shortName, altCacheKey)
    local displayName = (shortName ~= "" and shortName or "Игрок")
    local label = "|cff" .. hex .. displayName .. "|r"

    local chunks = splitSentences(text)
    for _, part in ipairs(chunks) do
        -- Keep queue tight (max 5 lines); drop lowest-priority oldest line first
        while #queue >= 5 do
            local dropIdx = 1
            for i = 1, #queue do
                if (queue[i].prio or 0) < (queue[dropIdx].prio or 0) then
                    dropIdx = i
                end
            end
            table.remove(queue, dropIdx)
        end
        queue[#queue + 1] = {
            voiceID = vid,
            voiceKey = key,
            slot = slot,
            text = part,
            rawText = rawText,
            author = displayName,
            bnKey = altCacheKey,
            channel = channelKey or "say",
            speakerLabel = label,
            prio = prio,
        }
    end

    -- Whispers/raidLead jump to #1 in queue via popHighestPriority() without abruptly chopping current speech!
    playNext()
end

function Gov.StopAll()
    queue = {}
    isSpeaking = false
    currentPrio = 0
    if speakTimer then
        speakTimer:Cancel()
        speakTimer = nil
    end
    if C_VoiceChat and C_VoiceChat.StopSpeakingText then
        pcall(C_VoiceChat.StopSpeakingText)
    end
    if subtitleFrame then subtitleFrame:Hide() end
end

function Gov.SpeakSelf(text)
    local myName = UnitName("player") or "Вы"
    local myGuid = UnitGUID("player")
    Gov.Enqueue(myName, myGuid, text, nil, nil, true, "party")
end

function Gov.RunTestGroup()
    Gov.StopAll()
    Gov.Enqueue("Тралл", nil, "Локтар огар, герой! Говорун готов к бою.", "orc_male", 4, true, "party")
    Gov.Enqueue("Магни", nil, "За Стальгорн! Проверяю голос дворфа.", "dwarf_male", 0, true, "party")
    Gov.Enqueue("Джайна", nil, "Ура, русская озвучка звучит живо и чётко.", "human_female", 0, true, "party")
    Gov.Enqueue("Сильвана", nil, "Плеть не пройдёт. Удачи в бою!", "leaders", 2, true, "party")
end

local CHANNEL_MAP = {
    CHAT_MSG_SAY = "say",
    CHAT_MSG_YELL = "yell",
    CHAT_MSG_PARTY = "party",
    CHAT_MSG_PARTY_LEADER = "party",
    CHAT_MSG_RAID = "raid",
    CHAT_MSG_RAID_LEADER = "raidLead",
    CHAT_MSG_RAID_WARNING = "raidLead",
    CHAT_MSG_WHISPER = "whisper",
    CHAT_MSG_WHISPER_INFORM = "whisper",
    CHAT_MSG_BN_WHISPER = "whisper",
    CHAT_MSG_BN_WHISPER_INFORM = "whisper",
    CHAT_MSG_GUILD = "guild",
}

local f = CreateFrame("Frame")
f:RegisterEvent("ADDON_LOADED")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("UPDATE_MOUSEOVER_UNIT")
f:RegisterEvent("PLAYER_TARGET_CHANGED")
f:RegisterEvent("GROUP_ROSTER_UPDATE")
f:RegisterEvent("GUILD_ROSTER_UPDATE")
f:RegisterEvent("VOICE_CHAT_TTS_PLAYBACK_FINISHED")
f:RegisterEvent("VOICE_CHAT_TTS_PLAYBACK_FAILED")
f:RegisterEvent("CHAT_MSG_ADDON")
f:RegisterEvent("BN_CHAT_MSG_ADDON")
for ev, _ in pairs(CHANNEL_MAP) do
    f:RegisterEvent(ev)
end

f:SetScript("OnEvent", function(self, event, ...)
    if event == "ADDON_LOADED" then
        local name = ...
        if name ~= ADDON_NAME then return end
        if type(GovorunDB) ~= "table" then GovorunDB = {} end
        copyDefaults(GovorunDB, DEFAULTS)
        normalizeSavedKeys()
        ns.db = GovorunDB
        return
    end

    if event == "PLAYER_LOGIN" then
        local n = Gov.ScanVoices()
        refreshGuildSet()
        cacheUnit("player")
        if C_ChatInfo and C_ChatInfo.RegisterAddonMessagePrefix then
            pcall(C_ChatInfo.RegisterAddonMessagePrefix, SYNC_PREFIX)
        end
        if ns.CreateMinimapButton then ns.CreateMinimapButton() end
        if n == 0 then
            DEFAULT_CHAT_FRAME:AddMessage("|cfffbbf24Говорун:|r голоса SpokenRU не найдены — запустите ENABLE_COSY_IN_WOW.bat.")
        end
        C_Timer.After(3.0, function()
            requestGroupVoices()
            broadcastMyVoice()
        end)
        return
    end

    if event == "UPDATE_MOUSEOVER_UNIT" then
        cacheUnit("mouseover")
        return
    end

    if event == "PLAYER_TARGET_CHANGED" then
        cacheUnit("target")
        return
    end

    if event == "GROUP_ROSTER_UPDATE" then
        if IsInRaid and IsInRaid() then
            for i = 1, GetNumGroupMembers() do
                cacheUnit("raid" .. i)
            end
        elseif IsInGroup and IsInGroup() then
            for i = 1, GetNumSubgroupMembers() do
                cacheUnit("party" .. i)
            end
        end
        requestGroupVoices()
        broadcastMyVoice()
        return
    end

    if event == "CHAT_MSG_ADDON" then
        local prefix, msg, _, sender = ...
        if prefix ~= SYNC_PREFIX or type(msg) ~= "string" then return end
        local myName = UnitName("player")
        if myName and stripRealm(sender) == myName then return end
        if msg == "Q" then
            broadcastMyVoice(sender)
        else
            local spec = msg:match("^V|([a-z0-9_]+:?%d*)$")
            if spec then
                storeSyncedVoice(sender, spec)
            end
        end
        return
    end

    if event == "BN_CHAT_MSG_ADDON" then
        local prefix, msg, _, senderID = ...
        if prefix ~= SYNC_PREFIX or type(msg) ~= "string" then return end
        local spec = msg:match("^V|([a-z0-9_]+:?%d*)$")
        if msg == "Q" then
            local mySpec = getMySelfVoiceSpec()
            if mySpec and BNSendGameData and senderID then
                pcall(BNSendGameData, senderID, SYNC_PREFIX, "V|" .. mySpec)
            end
        elseif spec then
            local aliases = {}
            local sname = ""
            if C_BattleNet and C_BattleNet.GetGameAccountInfoByGUID and senderID then
                local ok, ga = pcall(C_BattleNet.GetGameAccountInfoByGUID, senderID)
                if ok and type(ga) == "table" and ga.characterName then
                    sname = ga.characterName
                end
            end
            if C_BattleNet and C_BattleNet.GetNumFriends and C_BattleNet.GetFriendAccountInfo and senderID then
                local okN, num = pcall(C_BattleNet.GetNumFriends)
                if okN and num and num > 0 then
                    for i = 1, num do
                        local ok, info = pcall(C_BattleNet.GetFriendAccountInfo, i)
                        local ga = ok and type(info) == "table" and info.gameAccountInfo or nil
                        if ga and ga.gameAccountID == senderID then
                            if ga.characterName then sname = ga.characterName end
                            if info.accountName then aliases[#aliases + 1] = info.accountName end
                            if info.bnetAccountID then aliases[#aliases + 1] = "bn:" .. tostring(info.bnetAccountID) end
                            break
                        end
                    end
                end
            end
            storeSyncedVoice(sname, spec, aliases)
        end
        return
    end

    if event == "GUILD_ROSTER_UPDATE" then
        refreshGuildSet()
        return
    end

    if event == "VOICE_CHAT_TTS_PLAYBACK_FINISHED" or event == "VOICE_CHAT_TTS_PLAYBACK_FAILED" then
        if speakTimer then
            speakTimer:Cancel()
            speakTimer = nil
        end
        isSpeaking = false
        currentPrio = 0
        if #queue > 0 then
            playNext()
        else
            hideSubtitleDelayed(0.9)
        end
        return
    end

    local chKey = CHANNEL_MAP[event]
    if not chKey or not ns.db or not ns.db.enabled then return end
    if not ns.db[chKey] then return end

    local msg, author, _, _, _, _, _, _, _, _, _, guid, bnSenderID = ...
    local altCacheKey, aliases = nil, nil
    if event == "CHAT_MSG_BN_WHISPER" then
        author, guid, altCacheKey, aliases = resolveBNetSender(bnSenderID, author)
    elseif event == "CHAT_MSG_BN_WHISPER_INFORM" then
        if not ns.db.selfSpeak then return end
        Gov.SpeakSelf(msg)
        return
    end

    local shortAuthor = stripRealm(author)
    if guid and guid ~= "" and shortAuthor ~= "" then
        cacheFromGuid(shortAuthor, guid)
    end

    if event == "CHAT_MSG_WHISPER_INFORM" then
        if not ns.db.selfSpeak then return end
        Gov.SpeakSelf(msg)
        return
    end

    local myName = UnitName("player")
    if myName and shortAuthor == myName and not ns.db.selfSpeak then
        return
    end

    Gov.Enqueue(author, guid, msg, nil, nil, false, chKey, altCacheKey, aliases)
end)

SLASH_GOVORUN1 = "/gov"
SLASH_GOVORUN2 = "/govorun"
SlashCmdList["GOVORUN"] = function(raw)
    local cmd, rest = (raw or ""):match("^%s*(%S*)%s*(.-)%s*$")
    cmd = string.lower(cmd or "")
    if cmd == "" or cmd == "ui" or cmd == "config" then
        if ns.ToggleUI then ns.ToggleUI() end
    elseif cmd == "say" then
        if rest ~= "" then Gov.SpeakSelf(rest) end
    elseif cmd == "test" then
        Gov.RunTestGroup()
    elseif cmd == "stop" then
        Gov.StopAll()
    elseif cmd == "on" then
        ns.db.enabled = true
        if ns.UpdateMinimapTint then ns.UpdateMinimapTint() end
    elseif cmd == "off" then
        ns.db.enabled = false
        Gov.StopAll()
        if ns.UpdateMinimapTint then ns.UpdateMinimapTint() end
    elseif cmd == "bug" then
        Gov.SaveBugReport()
    elseif cmd == "mute" then
        if rest ~= "" then
            Gov.MutePlayer(rest)
        else
            DEFAULT_CHAT_FRAME:AddMessage("|cff38bdf8Говорун:|r /gov mute <имя>")
        end
    elseif cmd == "unmute" then
        if rest ~= "" then
            Gov.UnmutePlayer(rest)
        else
            DEFAULT_CHAT_FRAME:AddMessage("|cff38bdf8Говорун:|r /gov unmute <имя>")
        end
    elseif cmd == "mutelist" then
        ensureCacheTables()
        local list = {}
        for k, v in pairs(GovorunDB.mutedPlayers) do
            if v then list[#list + 1] = k end
        end
        table.sort(list)
        DEFAULT_CHAT_FRAME:AddMessage("|cff38bdf8Говорун:|r мут: " .. (#list > 0 and table.concat(list, ", ") or "пусто"))
    elseif cmd == "voice" then
        local targetName, vkey, slotArg = rest:match("^(%S+)%s+(%S+)%s*(%d*)$")
        if not targetName or not vkey then
            DEFAULT_CHAT_FRAME:AddMessage("|cff38bdf8Говорун:|r /gov voice <имя> <голос|reset> [1..8]")
            DEFAULT_CHAT_FRAME:AddMessage("Пример: /gov voice Мила skyborne_female 2")
            return
        end
        local optSlot = (slotArg and slotArg ~= "") and (tonumber(slotArg) - 1) or nil
        Gov.SetVoiceOverride(targetName, vkey, optSlot)
    elseif cmd == "diag" then
        local n = Gov.ScanVoices()
        local cachedN = 0
        if GovorunDB and GovorunDB.playerCache then
            for _ in pairs(GovorunDB.playerCache) do cachedN = cachedN + 1 end
        end
        DEFAULT_CHAT_FRAME:AddMessage(string.format("|cff38bdf8Говорун:|r голосов %d/19 | leaders_id=%s | вкл=%s | я=%s | кэш=%d", n, tostring(voiceByKey["leaders"]), tostring(ns.db.enabled), tostring(ns.db.selfSpeak), cachedN))
        Gov.PreviewVoice("leaders", 19)
    end
end
