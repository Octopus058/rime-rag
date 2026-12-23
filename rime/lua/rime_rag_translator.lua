-- rime_rag_translator.lua
-- Translates `ur<query>` segments using terms returned by the rime_rag Python Sidecar.

local core = require("rime_rag_core")

local function is_prefix_continuation(prev_q, curr_q)
    if not prev_q or prev_q == "" or not curr_q or curr_q == "" then
        return false
    end
    return curr_q:sub(1, #prev_q) == prev_q or prev_q:sub(1, #curr_q) == curr_q
end

local function translator(input, seg, env)
    if not seg:has_tag("rime_rag") then
        return
    end
    if not input or input:sub(1, 2) ~= "ur" then
        return
    end

    -- Opportunistically consume any response already written to res.json
    core.poll_response()

    local query = input:sub(3)
    local default_tag = "RAG"

    if query == "" then
        if core.is_sidecar_alive() then
            yield(Candidate("rime_rag", seg.start, seg._end, "", "[" .. default_tag .. "] 输入简拼或全拼，如 urfxc"))
        else
            yield(Candidate("rime_rag", seg.start, seg._end, "", "[RAG离线] 请先启动 Sidecar"))
        end
        return
    end

    -- 1. Cache hit: yield immediately without disk I/O
    local cached = core.get_cached(query)
    if cached then
        if #cached.items == 0 then
            yield(Candidate("rime_rag", seg.start, seg._end, query, "[" .. default_tag .. "] 无匹配术语"))
            return
        end
        for _, item in ipairs(cached.items) do
            if item.text and item.text ~= "" then
                local tag = (item.comment and item.comment ~= "") and item.comment or default_tag
                yield(Candidate("rime_rag", seg.start, seg._end, item.text, "[" .. tag .. "]"))
            end
        end
        return
    end

    -- 2. Cache miss: dispatch async request to Sidecar
    local req_id = core.send_query(query, 8, "")
    if not req_id then
        yield(Candidate("rime_rag", seg.start, seg._end, query, "[RAG离线] 无法写入 IPC 目录"))
        return
    end

    -- If the same query has been waiting > 0.8s with no response, warn that Sidecar may be stopped.
    if core.pending_query == query and (os.clock() - core.pending_sent_at) > 0.8 then
        yield(Candidate("rime_rag", seg.start, seg._end, query, "[RAG未响应] 请确认 Sidecar 已启动"))
        return
    end

    -- Only reuse previous candidates when typing a continuation of the same word (e.g. fx -> fxc).
    if core.last_items and #core.last_items > 0 and is_prefix_continuation(core.last_items_query, query) then
        for i = 1, math.min(3, #core.last_items) do
            local prev = core.last_items[i]
            if prev.text and prev.text ~= "" then
                yield(Candidate("rime_rag", seg.start, seg._end, prev.text, "[" .. default_tag .. "…]"))
            end
        end
    else
        yield(Candidate("rime_rag", seg.start, seg._end, query, "[" .. default_tag .. " 检索中…]"))
    end
end

return translator
