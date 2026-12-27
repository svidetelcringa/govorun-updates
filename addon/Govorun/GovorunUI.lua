local _, ns = ...

local uiFrame = nil
local minimapBtn = nil

local function makeCheckbox(parent, label, key, x, y)
    local cb = CreateFrame("CheckButton", nil, parent, "UICheckButtonTemplate")
    cb:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
    cb:SetSize(24, 24)
    local txt = cb:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    txt:SetPoint("LEFT", cb, "RIGHT", 4, 0)
    txt:SetText(label)
    cb:SetScript("OnShow", function(self)
        self:SetChecked(ns.db and ns.db[key] and true or false)
    end)
    cb:SetScript("OnClick", function(self)
        if ns.db then
            ns.db[key] = self:GetChecked() and true or false
            if key == "enabled" and ns.UpdateMinimapTint then
                ns.UpdateMinimapTint()
            end
        end
    end)
    return cb
end

local function makeSlider(parent, label, key, minV, maxV, step, x, y, width)
    local sl = CreateFrame("Slider", nil, parent, "OptionsSliderTemplate")
    sl:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
    sl:SetWidth(width or 175)
    sl:SetMinMaxValues(minV, maxV)
    sl:SetValueStep(step)
    sl:SetObeyStepOnDrag(true)
    local tLabel = sl:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    tLabel:SetPoint("BOTTOMLEFT", sl, "TOPLEFT", 0, 2)
    sl:SetScript("OnShow", function(self)
        local v = (ns.db and tonumber(ns.db[key])) or 0
        self:SetValue(v)
        tLabel:SetText(string.format("%s: %d", label, v))
    end)
    sl:SetScript("OnValueChanged", function(self, value)
        local v = math.floor(value + 0.5)
        if ns.db then ns.db[key] = v end
        tLabel:SetText(string.format("%s: %d", label, v))
    end)
    return sl
end

local VOICE_FEMALE = {
    { key = "human_female",    label = "Человек (ж)" },
    { key = "skyborne_female", label = "Небеснорождённая (ж)" },
    { key = "nightelf_female", label = "Ночной эльф (ж)" },
    { key = "dwarf_female",    label = "Дворф (ж)" },
    { key = "gnome_female",    label = "Гном (ж)" },
    { key = "orc_female",      label = "Орк (ж)" },
    { key = "tauren_female",   label = "Таурен (ж)" },
    { key = "troll_female",    label = "Тролль (ж)" },
    { key = "undead_female",   label = "Нежить (ж)" },
}

local VOICE_MALE = {
    { key = "human_male",      label = "Человек (м)" },
    { key = "skyborne_male",   label = "Небеснорождённый (м)" },
    { key = "nightelf_male",   label = "Ночной эльф (м)" },
    { key = "dwarf_male",      label = "Дворф (м)" },
    { key = "gnome_male",      label = "Гном (м)" },
    { key = "orc_male",        label = "Орк (м)" },
    { key = "tauren_male",     label = "Таурен (м)" },
    { key = "troll_male",      label = "Тролль (м)" },
    { key = "undead_male",     label = "Нежить (м)" },
}

local LEADERS_LIST = {
    { slot = 0,  label = "Вариан" },
    { slot = 1,  label = "Тирион" },
    { slot = 2,  label = "Сильвана" },
    { slot = 3,  label = "Гаррош" },
    { slot = 4,  label = "Король-лич" },
    { slot = 5,  label = "Смертокрыл" },
    { slot = 6,  label = "Иллидан" },
    { slot = 7,  label = "Кил'джеден" },
    { slot = 8,  label = "Алекстраза" },
    { slot = 9,  label = "Гул'дан" },
    { slot = 10, label = "Кел'Тузад" },
    { slot = 11, label = "Медив" },
    { slot = 12, label = "Н'Зот" },
}

local CREATURES_LIST = {
    { slot = 13, label = "Дриада" },
    { slot = 14, label = "Хроми" },
    { slot = 15, label = "Дракон" },
    { slot = 16, label = "Банши" },
    { slot = 17, label = "Бес" },
    { slot = 18, label = "Хранитель" },
    { slot = 19, label = "Дриада WC3" },
}

local function buildVoicePopup(parent, anchorBtn, onPick)
    local p = CreateFrame("Frame", "GovorunVoicePickerPopup", parent, "BackdropTemplate")
    p:SetSize(336, 322)
    p:SetPoint("TOPLEFT", anchorBtn, "BOTTOMLEFT", 0, -2)
    p:SetFrameStrata("DIALOG")
    p:SetBackdrop({
        bgFile = "Interface\\Buttons\\WHITE8x8",
        edgeFile = "Interface\\Buttons\\WHITE8x8",
        edgeSize = 1,
    })
    p:SetBackdropColor(0.05, 0.06, 0.09, 0.98)
    p:SetBackdropBorderColor(0.22, 0.74, 0.97, 0.75)

    local function makeItem(choice, x, y, w)
        local b = CreateFrame("Button", nil, p, "UIPanelButtonTemplate")
        b:SetSize(w, 24)
        b:SetPoint("TOPLEFT", p, "TOPLEFT", x, y)
        b:SetText(choice.label)
        b:SetScript("OnClick", function()
            onPick(choice)
            p:Hide()
        end)
    end

    for i, ch in ipairs(VOICE_FEMALE) do
        makeItem(ch, 8, -8 - (i - 1) * 26, 156)
    end
    for i, ch in ipairs(VOICE_MALE) do
        makeItem(ch, 172, -8 - (i - 1) * 26, 156)
    end
    makeItem({ key = "leaders_group", label = "Лидеры (13)" }, 8, -8 - 9 * 26 - 6, 156)
    makeItem({ key = "creatures_group", label = "Существа (7)" }, 172, -8 - 9 * 26 - 6, 156)
    makeItem({ key = "reset", label = "Сброс (автоопределение)" }, 8, -8 - 10 * 26 - 8, 320)
    p:Hide()
    return p
end

local VOICE_LABELS = {
    human_female = "Человек (ж)", human_male = "Человек (м)",
    skyborne_female = "Небеснорождённая (ж)", skyborne_male = "Небеснорождённый (м)",
    nightelf_female = "Ночной эльф (ж)", nightelf_male = "Ночной эльф (м)",
    dwarf_female = "Дворф (ж)", dwarf_male = "Дворф (м)",
    gnome_female = "Гном (ж)", gnome_male = "Гном (м)",
    orc_female = "Орк (ж)", orc_male = "Орк (м)",
    tauren_female = "Таурен (ж)", tauren_male = "Таурен (м)",
    troll_female = "Тролль (ж)", troll_male = "Тролль (м)",
    undead_female = "Нежить (ж)", undead_male = "Нежить (м)",
    leaders = "Лидеры",
}

local function createUI()
    local f = CreateFrame("Frame", "GovorunOptionsFrame", UIParent, "BackdropTemplate")
    f:SetSize(470, 666)
    f:SetPoint("CENTER")
    f:SetBackdrop({
        bgFile = "Interface\\Buttons\\WHITE8x8",
        edgeFile = "Interface\\Buttons\\WHITE8x8",
        edgeSize = 1,
    })
    f:SetBackdropColor(0.06, 0.07, 0.10, 0.96)
    f:SetBackdropBorderColor(0.22, 0.74, 0.97, 0.65)
    f:SetMovable(true)
    f:EnableMouse(true)
    f:RegisterForDrag("LeftButton")
    f:SetScript("OnDragStart", f.StartMoving)
    f:SetScript("OnDragStop", f.StopMovingOrSizing)
    f:SetClampedToScreen(true)
    tinsert(UISpecialFrames, "GovorunOptionsFrame")

    local title = f:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    title:SetPoint("TOPLEFT", f, "TOPLEFT", 18, -16)
    title:SetText("|cff38bdf8Говорун|r")

    local sub = f:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
    sub:SetPoint("LEFT", title, "RIGHT", 8, -1)
    sub:SetText("18 рас + лидеры")

    local close = CreateFrame("Button", nil, f, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT", f, "TOPRIGHT", -6, -6)

    makeCheckbox(f, "Включить озвучку", "enabled", 16, -48)
    makeCheckbox(f, "Мои сообщения", "selfSpeak", 16, -74)
    makeCheckbox(f, "Только русский текст", "onlyCyrillic", 16, -100)
    makeCheckbox(f, "Анти-спам в столицах", "antiSpam", 16, -126)
    makeCheckbox(f, "В столицах /say от своих", "quietCapitalSay", 16, -152)
    makeCheckbox(f, "Субтитры", "subtitles", 16, -178)

    local cbUncens = CreateFrame("CheckButton", nil, f, "UICheckButtonTemplate")
    cbUncens:SetPoint("TOPLEFT", f, "TOPLEFT", 16, -204)
    cbUncens:SetSize(24, 24)
    local tUncens = cbUncens:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    tUncens:SetPoint("LEFT", cbUncens, "RIGHT", 4, 0)
    tUncens:SetText("Без цензуры чата WoW")
    cbUncens:SetScript("OnShow", function(self)
        local ok, pf = pcall(GetCVarBool, "profanityFilter")
        self:SetChecked(ok and not pf or false)
    end)
    cbUncens:SetScript("OnClick", function(self)
        local uncens = self:GetChecked() and true or false
        pcall(SetCVar, "profanityFilter", uncens and "0" or "1")
    end)

    local chTitle = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    chTitle:SetPoint("TOPLEFT", f, "TOPLEFT", 242, -40)
    chTitle:SetText("Каналы:")

    makeCheckbox(f, "Сказать (/say)", "say", 238, -54)
    makeCheckbox(f, "Крик (/yell)", "yell", 238, -80)
    makeCheckbox(f, "Группа (/p)", "party", 238, -106)
    makeCheckbox(f, "Рейд (/ra)", "raid", 238, -132)
    makeCheckbox(f, "Рейд-лидер /rw", "raidLead", 238, -158)
    makeCheckbox(f, "Шёпот (/w)", "whisper", 238, -184)
    makeCheckbox(f, "Гильдия (/g)", "guild", 238, -210)

    makeSlider(f, "Громкость", "volume", 10, 100, 5, 22, -258, 178)
    makeSlider(f, "Скорость", "rate", -5, 5, 1, 244, -258, 178)

    -- Divider line
    local div = f:CreateTexture(nil, "ARTWORK")
    div:SetColorTexture(0.22, 0.74, 0.97, 0.28)
    div:SetSize(434, 1)
    div:SetPoint("TOPLEFT", f, "TOPLEFT", 18, -296)

    -- Voice assignment section (clean 4-row layout, 1-click timbre preview)
    local vLabel = f:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    vLabel:SetPoint("TOPLEFT", f, "TOPLEFT", 18, -306)
    vLabel:SetText("|cff38bdf8Голос для игрока|r  |cff94a3b8(клик по кнопке сразу проигрывает голос)|r")

    -- Row 1: Who
    local nameBox = CreateFrame("EditBox", nil, f, "InputBoxTemplate")
    nameBox:SetSize(166, 22)
    nameBox:SetPoint("TOPLEFT", f, "TOPLEFT", 24, -330)
    nameBox:SetAutoFocus(false)
    nameBox:SetMaxLetters(40)
    nameBox:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
    nameBox:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)

    -- Live current voice readout for the typed/selected player
    local curLbl = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    curLbl:SetPoint("TOPLEFT", f, "TOPLEFT", 20, -356)
    curLbl:SetPoint("RIGHT", f, "RIGHT", -18, 0)
    curLbl:SetJustifyH("LEFT")
    curLbl:SetText("|cff94a3b8Сейчас:|r —")

    local bSelfPick = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bSelfPick:SetSize(44, 24)
    bSelfPick:SetPoint("LEFT", nameBox, "RIGHT", 8, 0)
    bSelfPick:SetText("Я")

    local bPick = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bPick:SetSize(62, 24)
    bPick:SetPoint("LEFT", bSelfPick, "RIGHT", 6, 0)
    bPick:SetText("Цель")

    local bLast = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bLast:SetSize(96, 24)
    bLast:SetPoint("LEFT", bPick, "RIGHT", 6, 0)
    bLast:SetText("Последний")

    -- Row 2: Race / category dropdown (2-column popup)
    local selectedChoice = VOICE_FEMALE[1]
    local selectedMode = "race" -- "race", "leaders_group", "creatures_group", "reset"
    local selectedSlot = nil -- nil = auto by name hash, 0..N-1 = explicit timbre

    local bVoice = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bVoice:SetSize(428, 26)
    bVoice:SetPoint("TOPLEFT", f, "TOPLEFT", 20, -378)
    bVoice:SetText("Раса: " .. selectedChoice.label .. "  (нажми для выбора)")

    -- Row 3A: Inline clickable timbre buttons [Авто] [1]..[8] (for normal races)
    local slotBtns = {}
    -- Row 3B: Named Leader buttons (13)
    local leaderBtns = {}
    -- Row 3C: Named Creature buttons (6)
    local creatureBtns = {}

    local function refreshSlotButtons()
        local isRace = (selectedMode == "race")
        local isLeaders = (selectedMode == "leaders_group")
        local isCreatures = (selectedMode == "creatures_group")
        local maxN = isRace and ns.Gov.GetVoiceSlots(selectedChoice.key) or 0

        for idx, btn in pairs(slotBtns) do
            if idx == 0 then
                btn:SetShown(isRace)
                btn:SetText(selectedSlot == nil and "|cff38bdf8Авто|r" or "Авто")
            else
                if isRace and idx <= maxN then
                    btn:Show()
                    local active = (selectedSlot == (idx - 1))
                    btn:SetText(active and ("|cff38bdf8" .. idx .. "|r") or tostring(idx))
                else
                    btn:Hide()
                end
            end
        end

        for i, entry in ipairs(LEADERS_LIST) do
            local btn = leaderBtns[i]
            if btn then
                btn:SetShown(isLeaders)
                local active = (selectedSlot == entry.slot)
                btn:SetText(active and ("|cff38bdf8" .. entry.label .. "|r") or entry.label)
            end
        end

        for i, entry in ipairs(CREATURES_LIST) do
            local btn = creatureBtns[i]
            if btn then
                btn:SetShown(isCreatures)
                local active = (selectedSlot == entry.slot)
                btn:SetText(active and ("|cff38bdf8" .. entry.label .. "|r") or entry.label)
            end
        end
    end

    local function syncFromNameBox()
        local nm = nameBox:GetText()
        if not nm or nm == "" then
            curLbl:SetText("|cff94a3b8Сейчас:|r введи имя или нажми «Я» / «Цель» / «Последний»")
            return
        end
        local vk, vs, src = ns.Gov.DescribePlayerVoice(nm)
        if not vk then
            curLbl:SetText("|cff94a3b8Сейчас:|r не определён")
            return
        end
        local col = (src == "закреплён") and "|cff34d399" or ((src == "назначен") and "|cff38bdf8" or "|cfffbbf24")
        local named = ns.Gov.GetNamedSlotLabel(vk, vs)
        if vk == "leaders" then
            if vs ~= nil and vs >= 13 then
                selectedMode = "creatures_group"
                selectedChoice = { key = "leaders", label = "Существа" }
                bVoice:SetText("Категория: Существа (7)  (нажми для выбора)")
            else
                selectedMode = "leaders_group"
                selectedChoice = { key = "leaders", label = "Лидеры" }
                bVoice:SetText("Категория: Лидеры (13)  (нажми для выбора)")
            end
            selectedSlot = vs
            curLbl:SetText(string.format("|cff94a3b8Сейчас у %s:|r %s%s|r (%s)", nm, col, named or ("#" .. tostring((vs or 0) + 1)), src))
        else
            local lbl = VOICE_LABELS[vk] or vk
            local slotStr = (vs ~= nil) and (" #" .. tostring(vs + 1)) or ""
            selectedMode = "race"
            selectedChoice = { key = vk, label = lbl }
            selectedSlot = vs
            bVoice:SetText("Раса: " .. lbl .. "  (нажми для выбора)")
            curLbl:SetText(string.format("|cff94a3b8Сейчас у %s:|r %s%s%s|r (%s)", nm, col, lbl, slotStr, src))
        end
        refreshSlotButtons()
    end

    nameBox:SetScript("OnTextChanged", function(_, userInput)
        if userInput then syncFromNameBox() end
    end)
    bSelfPick:SetScript("OnClick", function()
        nameBox:SetText(UnitName("player") or "")
        nameBox:ClearFocus()
        syncFromNameBox()
    end)
    bPick:SetScript("OnClick", function()
        local tn = UnitExists("target") and UnitIsPlayer("target") and UnitName("target") or nil
        if tn and tn ~= "" then
            nameBox:SetText(tn)
            nameBox:ClearFocus()
            syncFromNameBox()
        end
    end)
    bLast:SetScript("OnClick", function()
        local ln = ns.Gov.GetLastSpeaker()
        if ln and ln ~= "" then
            nameBox:SetText(ln)
            nameBox:ClearFocus()
            syncFromNameBox()
        end
    end)

    local bAuto = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bAuto:SetSize(58, 24)
    bAuto:SetPoint("TOPLEFT", f, "TOPLEFT", 20, -412)
    bAuto:SetScript("OnClick", function()
        selectedSlot = nil
        refreshSlotButtons()
    end)
    slotBtns[0] = bAuto

    for i = 1, 8 do
        local sb = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
        sb:SetSize(34, 24)
        sb:SetPoint("TOPLEFT", f, "TOPLEFT", 86 + (i - 1) * 40, -412)
        sb:SetScript("OnClick", function()
            selectedSlot = i - 1
            refreshSlotButtons()
            if selectedChoice.key ~= "reset" then
                ns.Gov.PreviewVoice(selectedChoice.key, i - 1)
            end
        end)
        slotBtns[i] = sb
    end

    -- Named Leaders grid (4 per row -> 4 rows max, 428px wide)
    for i, entry in ipairs(LEADERS_LIST) do
        local lb = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
        lb:SetSize(102, 23)
        lb:SetFrameLevel(f:GetFrameLevel() + 2)
        local colIdx = (i - 1) % 4
        local rowIdx = math.floor((i - 1) / 4)
        lb:SetPoint("TOPLEFT", f, "TOPLEFT", 20 + colIdx * 108, -410 - rowIdx * 26)
        lb:SetText(entry.label)
        lb:SetScript("OnClick", function()
            selectedSlot = entry.slot
            refreshSlotButtons()
            ns.Gov.PreviewVoice("leaders", entry.slot)
        end)
        leaderBtns[i] = lb
    end

    -- Named Creatures grid (3 per row -> 2 rows)
    for i, entry in ipairs(CREATURES_LIST) do
        local cb = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
        cb:SetSize(136, 26)
        cb:SetFrameLevel(f:GetFrameLevel() + 2)
        local colIdx = (i - 1) % 3
        local rowIdx = math.floor((i - 1) / 3)
        cb:SetPoint("TOPLEFT", f, "TOPLEFT", 20 + colIdx * 144, -412 - rowIdx * 32)
        cb:SetText(entry.label)
        cb:SetScript("OnClick", function()
            selectedSlot = entry.slot
            refreshSlotButtons()
            ns.Gov.PreviewVoice("leaders", entry.slot)
        end)
        creatureBtns[i] = cb
    end

    refreshSlotButtons()

    local voicePopup = buildVoicePopup(f, bVoice, function(ch)
        if ch.key == "leaders_group" then
            selectedMode = "leaders_group"
            selectedChoice = { key = "leaders", label = "Лидеры" }
            selectedSlot = 0
            bVoice:SetText("Категория: Лидеры (13)  (нажми для выбора)")
        elseif ch.key == "creatures_group" then
            selectedMode = "creatures_group"
            selectedChoice = { key = "leaders", label = "Существа" }
            selectedSlot = 13
            bVoice:SetText("Категория: Существа (7)  (нажми для выбора)")
        elseif ch.key == "reset" then
            selectedMode = "reset"
            selectedChoice = { key = "reset", label = "Сброс" }
            selectedSlot = nil
            bVoice:SetText("Раса: Сброс (автоопределение)")
        else
            selectedMode = "race"
            selectedChoice = ch
            selectedSlot = nil
            bVoice:SetText("Раса: " .. ch.label .. "  (нажми для выбора)")
        end
        refreshSlotButtons()
    end)

    bVoice:SetScript("OnClick", function()
        if voicePopup:IsShown() then
            voicePopup:Hide()
        else
            voicePopup:Show()
        end
    end)
    f:HookScript("OnHide", function()
        if voicePopup then voicePopup:Hide() end
    end)

    -- Saved overrides readout
    local savedLbl = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    savedLbl:SetPoint("TOPLEFT", f, "TOPLEFT", 20, -552)
    savedLbl:SetPoint("RIGHT", f, "RIGHT", -18, 0)
    savedLbl:SetJustifyH("LEFT")
    savedLbl:SetWordWrap(true)
    local function refreshSavedText()
        savedLbl:SetText("|cff94a3b8Назначено:|r " .. ns.Gov.GetOverridesText(VOICE_LABELS))
    end

    -- Row 4: Actions (pushed cleanly below 4-row leader grid)
    local bAssign = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bAssign:SetSize(166, 26)
    bAssign:SetPoint("TOPLEFT", f, "TOPLEFT", 20, -520)
    bAssign:SetText("Сохранить голос")
    bAssign:SetScript("OnClick", function()
        local nm = nameBox:GetText()
        if ns.Gov.SetVoiceOverride(nm, selectedChoice.key, selectedSlot) then
            refreshSavedText()
            syncFromNameBox()
        end
    end)

    local bMute = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bMute:SetSize(124, 26)
    bMute:SetPoint("LEFT", bAssign, "RIGHT", 10, 0)
    bMute:SetText("Мут / Размут")
    bMute:SetScript("OnClick", function()
        local nm = nameBox:GetText()
        if not nm or nm == "" then return end
        if ns.Gov.IsMuted(nm) then
            ns.Gov.UnmutePlayer(nm)
        else
            ns.Gov.MutePlayer(nm)
        end
    end)

    local bBug = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bBug:SetSize(118, 26)
    bBug:SetPoint("LEFT", bMute, "RIGHT", 10, 0)
    bBug:SetText("Баг-лог")
    bBug:SetScript("OnClick", function()
        ns.Gov.SaveBugReport()
    end)

    local bSelf = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bSelf:SetSize(134, 28)
    bSelf:SetPoint("BOTTOMLEFT", f, "BOTTOMLEFT", 18, 42)
    bSelf:SetText("Тест себя")
    bSelf:SetScript("OnClick", function()
        ns.Gov.SpeakSelf("Привет! Говорун звучит живо и без задержек.")
    end)

    local bGroup = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bGroup:SetSize(134, 28)
    bGroup:SetPoint("LEFT", bSelf, "RIGHT", 10, 0)
    bGroup:SetText("Тест 4 рас")
    bGroup:SetScript("OnClick", function()
        ns.Gov.RunTestGroup()
    end)

    local bStop = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
    bStop:SetSize(134, 28)
    bStop:SetPoint("LEFT", bGroup, "RIGHT", 10, 0)
    bStop:SetText("Стоп")
    bStop:SetScript("OnClick", function()
        ns.Gov.StopAll()
    end)

    local status = f:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    status:SetPoint("BOTTOMLEFT", f, "BOTTOMLEFT", 18, 15)
    f:SetScript("OnShow", function()
        local n = ns.Gov.ScanVoices()
        local color = (n >= 18) and "|cff34d399" or "|cfffbbf24"
        local tn = UnitExists("target") and UnitIsPlayer("target") and UnitName("target") or nil
        if (not tn or tn == "") and nameBox:GetText() == "" then
            tn = ns.Gov.GetLastSpeaker()
        end
        if tn and tn ~= "" then nameBox:SetText(tn) end
        syncFromNameBox()
        refreshSavedText()
        status:SetText(string.format("Голоса: %s%d/19|r  ·  ПКМ по кнопке у миникарты — мут", color, n))
    end)

    f:Hide()
    return f
end

function ns.ToggleUI()
    if not uiFrame then
        uiFrame = createUI()
    end
    if uiFrame:IsShown() then
        uiFrame:Hide()
    else
        uiFrame:Show()
    end
end

local function positionMinimapButton()
    if not minimapBtn then return end
    local angle = math.rad(ns.db and ns.db.minimapAngle or 220)
    local r = 80
    minimapBtn:ClearAllPoints()
    minimapBtn:SetPoint("CENTER", Minimap, "CENTER", math.cos(angle) * r, math.sin(angle) * r)
end

function ns.UpdateMinimapTint()
    if not minimapBtn or not minimapBtn.icon then return end
    if ns.db and ns.db.enabled then
        minimapBtn.icon:SetVertexColor(0.22, 0.74, 0.97, 1)
    else
        minimapBtn.icon:SetVertexColor(0.55, 0.55, 0.55, 0.85)
    end
end

function ns.CreateMinimapButton()
    if minimapBtn or not Minimap then return end
    local btn = CreateFrame("Button", "GovorunMinimapButton", Minimap)
    btn:SetSize(31, 31)
    btn:SetFrameStrata("MEDIUM")
    btn:SetFrameLevel(8)
    btn:RegisterForClicks("LeftButtonUp", "RightButtonUp")
    btn:RegisterForDrag("LeftButton")
    btn:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")

    local bg = btn:CreateTexture(nil, "BACKGROUND")
    bg:SetSize(22, 22)
    bg:SetPoint("CENTER", 0, 0)
    bg:SetColorTexture(0.06, 0.08, 0.12, 0.9)

    local icon = btn:CreateTexture(nil, "ARTWORK")
    icon:SetSize(18, 18)
    icon:SetPoint("CENTER", 0, 0)
    icon:SetTexture("Interface\\Common\\VoiceChat-Speaker")
    btn.icon = icon

    local border = btn:CreateTexture(nil, "OVERLAY")
    border:SetSize(52, 52)
    border:SetPoint("TOPLEFT", 0, 0)
    border:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")

    btn:SetScript("OnClick", function(self, button)
        if button == "RightButton" then
            ns.db.enabled = not ns.db.enabled
            if not ns.db.enabled then ns.Gov.StopAll() end
            ns.UpdateMinimapTint()
        else
            ns.ToggleUI()
        end
    end)

    btn:SetScript("OnDragStart", function(self)
        self:SetScript("OnUpdate", function()
            local mx, my = Minimap:GetCenter()
            local cx, cy = GetCursorPosition()
            local scale = UIParent:GetEffectiveScale()
            cx, cy = cx / scale, cy / scale
            local deg = math.deg(math.atan2(cy - my, cx - mx))
            ns.db.minimapAngle = deg
            positionMinimapButton()
        end)
    end)
    btn:SetScript("OnDragStop", function(self)
        self:SetScript("OnUpdate", nil)
    end)

    btn:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_LEFT")
        GameTooltip:AddLine("|cff38bdf8Говорун|r")
        GameTooltip:AddLine("ЛКМ — настройки", 0.85, 0.85, 0.85)
        GameTooltip:AddLine("ПКМ — вкл/выкл озвучку", 0.85, 0.85, 0.85)
        GameTooltip:Show()
    end)
    btn:SetScript("OnLeave", function() GameTooltip:Hide() end)

    minimapBtn = btn
    positionMinimapButton()
    ns.UpdateMinimapTint()
end
