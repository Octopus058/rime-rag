-- rime_rag_processor.lua
-- Handles synthetic VK_F24 wakeup events from Python Sidecar and Tab manual refresh fallback.

local core = require("rime_rag_core")

local kRejected = 0
local kAccepted = 1
local kNoop = 2

local function is_rag_mode(context)
    if not context or not context:is_composing() then
        return false
    end
    local input = context.input or ""
    return input:sub(1, 2) == "ur"
end

local function processor(key, env)
    local context = env.engine.context
    local repr = key:repr()

    -- 1. Catch synthetic F24 wakeup sent by Sidecar after writing res.json
    if repr == "F24" or repr == "Release+F24" then
        if key:release() then
            if is_rag_mode(context) then
                return kAccepted
            end
            return kNoop
        end

        if is_rag_mode(context) then
            local updated = core.poll_response()
            if updated then
                context:refresh_non_confirmed_composition()
            end
            return kAccepted
        end

        -- Swallow stray F24 if we sent a request within the last 1.5s
        if (os.clock() - core.pending_sent_at) < 1.5 then
            return kAccepted
        end
        return kNoop
    end

    -- 2. Manual refresh fallback (useful in elevated UAC windows where SendInput is blocked)
    if repr == "Tab" and not key:release() and is_rag_mode(context) then
        core.poll_response()
        context:refresh_non_confirmed_composition()
        return kAccepted
    end

    return kNoop
end

return processor
