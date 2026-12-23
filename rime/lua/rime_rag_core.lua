-- rime_rag_core.lua
-- Shared IPC state, minimal UTF-8 JSON codec, and short-lived cache for rime_rag.

local M = {}

local function get_ipc_dir()
    local local_app_data = os.getenv("LOCALAPPDATA") or os.getenv("TEMP") or "."
    return local_app_data .. "\\rime_rag\\ipc"
end

M.ipc_dir = get_ipc_dir()
M.req_path = M.ipc_dir .. "\\req.json"
M.res_path = M.ipc_dir .. "\\res.json"

M.req_seq = math.floor((os.time() % 100000) * 100)
M.pending_req_id = nil
M.pending_query = nil
M.pending_sent_at = 0
M.last_req_query = nil
M.last_res_req_id = -1
M.last_kb_name = ""
M.last_items = nil
M.last_items_query = nil

-- Simple bounded query cache: cache[query] = { items = {...}, kb = "...", ts = os.clock() }
M.cache = {}
M.cache_order = {}
M.CACHE_MAX = 64
M.CACHE_TTL_SEC = 15.0

-- Minimal JSON string escaper
local function json_escape(str)
    str = tostring(str or "")
    str = str:gsub("\\", "\\\\")
    str = str:gsub('"', '\\"')
    str = str:gsub("\n", "\\n")
    str = str:gsub("\r", "\\r")
    str = str:gsub("\t", "\\t")
    return '"' .. str .. '"'
end

function M.encode_request(req_id, query, limit, context)
    local ts_ms = math.floor(os.time() * 1000)
    return string.format(
        '{"req_id":%d,"query":%s,"limit":%d,"ts_ms":%d,"context":%s}',
        req_id,
        json_escape(query),
        limit or 8,
        ts_ms,
        json_escape(context or "")
    )
end

-- Minimal recursive-descent JSON decoder (supports UTF-8 & \uXXXX escapes)
local function decode_json(str)
    if type(str) ~= "string" or #str == 0 then
        return nil
    end
    local pos = 1
    local len = #str

    local function skip_ws()
        while pos <= len do
            local b = str:byte(pos)
            if b == 32 or b == 9 or b == 10 or b == 13 then
                pos = pos + 1
            else
                break
            end
        end
    end

    local parse_value

    local function parse_string()
        pos = pos + 1 -- skip opening '"'
        local out = {}
        while pos <= len do
            local ch = str:sub(pos, pos)
            if ch == '"' then
                pos = pos + 1
                return table.concat(out)
            elseif ch == "\\" then
                pos = pos + 1
                local esc = str:sub(pos, pos)
                if esc == '"' or esc == "\\" or esc == "/" then
                    out[#out + 1] = esc
                    pos = pos + 1
                elseif esc == "n" then
                    out[#out + 1] = "\n"
                    pos = pos + 1
                elseif esc == "r" then
                    out[#out + 1] = "\r"
                    pos = pos + 1
                elseif esc == "t" then
                    out[#out + 1] = "\t"
                    pos = pos + 1
                elseif esc == "b" then
                    out[#out + 1] = "\b"
                    pos = pos + 1
                elseif esc == "f" then
                    out[#out + 1] = "\f"
                    pos = pos + 1
                elseif esc == "u" then
                    local hex = str:sub(pos + 1, pos + 4)
                    local code = tonumber(hex, 16)
                    if code and utf8 and utf8.char then
                        out[#out + 1] = utf8.char(code)
                    end
                    pos = pos + 5
                else
                    pos = pos + 1
                end
            else
                out[#out + 1] = ch
                pos = pos + 1
            end
        end
        return nil
    end

    local function parse_number()
        local start = pos
        local s, e = str:find("^-?%d+%.?%d*[eE]?[+-]?%d*", pos)
        if not s then
            return nil
        end
        pos = e + 1
        return tonumber(str:sub(start, e))
    end

    local function parse_array()
        pos = pos + 1 -- skip '['
        local arr = {}
        skip_ws()
        if str:sub(pos, pos) == "]" then
            pos = pos + 1
            return arr
        end
        while pos <= len do
            skip_ws()
            local val = parse_value()
            arr[#arr + 1] = val
            skip_ws()
            local ch = str:sub(pos, pos)
            if ch == "," then
                pos = pos + 1
            elseif ch == "]" then
                pos = pos + 1
                return arr
            else
                return nil
            end
        end
        return nil
    end

    local function parse_object()
        pos = pos + 1 -- skip '{'
        local obj = {}
        skip_ws()
        if str:sub(pos, pos) == "}" then
            pos = pos + 1
            return obj
        end
        while pos <= len do
            skip_ws()
            if str:sub(pos, pos) ~= '"' then
                return nil
            end
            local key = parse_string()
            if key == nil then
                return nil
            end
            skip_ws()
            if str:sub(pos, pos) ~= ":" then
                return nil
            end
            pos = pos + 1
            skip_ws()
            obj[key] = parse_value()
            skip_ws()
            local ch = str:sub(pos, pos)
            if ch == "," then
                pos = pos + 1
            elseif ch == "}" then
                pos = pos + 1
                return obj
            else
                return nil
            end
        end
        return nil
    end

    parse_value = function()
        skip_ws()
        local ch = str:sub(pos, pos)
        if ch == '"' then
            return parse_string()
        elseif ch == "{" then
            return parse_object()
        elseif ch == "[" then
            return parse_array()
        elseif ch == "t" and str:sub(pos, pos + 3) == "true" then
            pos = pos + 4
            return true
        elseif ch == "f" and str:sub(pos, pos + 4) == "false" then
            pos = pos + 5
            return false
        elseif ch == "n" and str:sub(pos, pos + 3) == "null" then
            pos = pos + 4
            return nil
        else
            return parse_number()
        end
    end

    local ok, res = pcall(parse_value)
    if not ok then
        return nil
    end
    return res
end

M.decode_json = decode_json

local function put_cache(query, items, kb)
    if not query or query == "" then
        return
    end
    if not M.cache[query] then
        M.cache_order[#M.cache_order + 1] = query
        if #M.cache_order > M.CACHE_MAX then
            local oldest = table.remove(M.cache_order, 1)
            M.cache[oldest] = nil
        end
    end
    M.cache[query] = {
        items = items or {},
        kb = kb or "",
        ts = os.clock(),
    }
end

function M.get_cached(query)
    local entry = M.cache[query]
    if not entry then
        return nil
    end
    if (os.clock() - entry.ts) > M.CACHE_TTL_SEC then
        M.cache[query] = nil
        return nil
    end
    return entry
end

function M.read_response()
    local f = io.open(M.res_path, "rb")
    if not f then
        return nil
    end
    local raw = f:read("*a")
    f:close()
    if not raw or #raw == 0 then
        return nil
    end
    return decode_json(raw)
end

-- Check res.json; returns true if a new pending response just arrived.
function M.poll_response()
    local res = M.read_response()
    if not res or type(res) ~= "table" then
        return false
    end

    local req_id = tonumber(res.req_id) or -1
    if res.kb and res.kb ~= "" then
        if M.last_kb_name ~= "" and M.last_kb_name ~= res.kb then
            -- Active KB changed on Sidecar hot-reload: invalidate Lua cache immediately.
            M.cache = {}
            M.cache_order = {}
            M.last_items = nil
            M.last_items_query = nil
        end
        M.last_kb_name = res.kb
    end

    if req_id > 0 and req_id ~= M.last_res_req_id then
        M.last_res_req_id = req_id
        local items = type(res.items) == "table" and res.items or {}
        local res_query = type(res.query) == "string" and res.query or nil
        if res_query and res_query ~= "" then
            put_cache(res_query, items, res.kb)
            M.last_items = items
            M.last_items_query = res_query
        end
        if M.pending_req_id == req_id then
            if M.pending_query and (not res_query or res_query == "") then
                put_cache(M.pending_query, items, res.kb)
                M.last_items = items
                M.last_items_query = M.pending_query
            end
            M.pending_req_id = nil
            M.pending_query = nil
            return true
        end
        if res_query and M.pending_query == res_query then
            M.pending_req_id = nil
            M.pending_query = nil
            return true
        end
    end

    return false
end

function M.send_query(query, limit, context)
    if not query or query == "" then
        return nil
    end
    -- Avoid duplicate disk writes for the exact same in-flight query.
    if M.pending_query == query and M.pending_req_id ~= nil and (os.clock() - M.pending_sent_at) < 0.5 then
        return M.pending_req_id
    end

    M.req_seq = M.req_seq + 1
    local req_id = M.req_seq
    local payload = M.encode_request(req_id, query, limit or 8, context or "")

    local f = io.open(M.req_path, "wb")
    if not f then
        return nil
    end
    f:write(payload)
    f:close()

    M.pending_req_id = req_id
    M.pending_query = query
    M.pending_sent_at = os.clock()
    M.last_req_query = query
    return req_id
end

function M.is_sidecar_alive()
    local res = M.read_response()
    return res ~= nil and (res.status == "ok" or res.status == "ready")
end

return M
