#include "ArchiveController.h"
#include "lib/Date.h"
#include <drogon/drogon.h>
#include <algorithm>
#include <cctype>
#include <sstream>

namespace lab
{
namespace
{
using Callback = std::function<void(const drogon::HttpResponsePtr &)>;
void archiveRequest(const drogon::orm::DbClientPtr &database,
                    const drogon::HttpRequestPtr &request, Callback callback,
                    const std::string &id, const std::string &operation, bool conditions = false)
{
    auto reply = [callback](int status, const Json::Value &body) {
        auto response = drogon::HttpResponse::newHttpJsonResponse(body);
        response->setStatusCode(static_cast<drogon::HttpStatusCode>(status));
        response->addHeader("Cache-Control", "no-store");
        callback(response);
    };
    auto fail = [reply](int status, const std::string &message) {
        Json::Value body; body["message"] = message; reply(status, body);
    };
    const auto user = request->session()->get<Json::Value>("user");
    const bool history = operation == "history" && request->method() == drogon::Get;
    if (user.isNull()) { fail(401, "请先登录。"); return; }
    if (user["role"] != "administrator")
    { fail(403, history ? "仅管理员可以查询运行历史。" : "仅管理员可以维护档案。"); return; }
    const auto digits = [](const std::string &value) {
        return std::all_of(value.begin(), value.end(), [](unsigned char c) { return std::isdigit(c); });
    };
    if (id.empty() || id.size() > 18 || !digits(id))
    { fail(400, "实验室编号无效。"); return; }
    const auto readResult = [reply](const drogon::orm::Result &rows) {
        Json::Value body; Json::CharReaderBuilder reader; std::string errors;
        std::istringstream stream(rows[0]["body"].as<std::string>());
        Json::parseFromStream(reader, stream, &body, &errors);
        const auto status = body["http_status"].asInt(); body.removeMember("http_status");
        reply(status, body);
    };
    if (history)
    {
        const auto from = request->getParameter("from");
        const auto to = request->getParameter("to");
        const auto equipment = request->getParameter("equipment_id");
        const auto offset = request->getParameter("offset");
        if ((!from.empty() && !validDate(from)) || (!to.empty() && !validDate(to)) ||
            (!from.empty() && !to.empty() && from > to))
        { fail(400, "请输入有效的 YYYY-MM-DD 日期，开始日期须早于或等于结束日期。"); return; }
        if (!equipment.empty() && (equipment.size() > 18 || !digits(equipment) || equipment.front() == '0'))
        { fail(400, "设备编号无效。"); return; }
        if (offset.size() > 9 || !digits(offset))
        { fail(400, "分页偏移量无效。"); return; }
        database->execSqlAsync(
            "SELECT resource_operating_history($1,$2,NULLIF($3,'')::bigint,NULLIF($4,'')::date,"
            "NULLIF($5,'')::date,COALESCE(NULLIF($6,'')::integer,0))::text AS body",
            readResult, [fail](const drogon::orm::DrogonDbException &) {
                fail(503, "运行历史暂不可用，请稍后重试。");
            }, user["id"].asString(), id, equipment, from, to, offset);
        return;
    }
    Json::Value body(Json::objectValue);
    if (operation != "overview")
    {
        const auto payload = request->getJsonObject();
        if (!payload || !payload->isObject()) { fail(400, "请提交 JSON 对象。"); return; }
        if (!conditions && operation == "equipment-import")
        {
            if (!(*payload)["commit"].isBool() || !(*payload)["rows"].isArray())
            { fail(400, "请提交设备行列表和确认状态。"); return; }
            database->execSqlAsync("SELECT import_equipment_archives($1,$2,$3,$4::jsonb)::text AS body",
                readResult, [fail](const drogon::orm::DrogonDbException &) {
                    fail(503, "档案服务暂不可用，请刷新核对导入状态。");
                }, user["id"].asString(), id, (*payload)["commit"].asBool(), (*payload)["rows"].toStyledString());
            return;
        }
        body = *payload;
        if (conditions && operation == "opening")
        {
            if (!body["date"].isString() || !validDate(body["date"].asString()))
            { fail(400, "日期请使用有效的 YYYY-MM-DD 日期。"); return; }
        }
        if (!conditions && operation == "equipment" &&
            (!body["purchased_on"].isString() || !body["accepted_on"].isString() ||
             !validDate(body["purchased_on"].asString()) || !validDate(body["accepted_on"].asString())))
        { fail(400, "购入和验收日期请使用有效的 YYYY-MM-DD 日期。"); return; }
        if ((!conditions && operation != "laboratory" && operation != "equipment" && operation != "managers") ||
            (conditions && operation != "opening" && operation != "permission" && operation != "category" &&
                           operation != "requirement" && operation != "student"))
        { fail(400, "未知档案操作。"); return; }
    }
    Json::StreamWriterBuilder writer; writer["indentation"] = "";
    database->execSqlAsync(conditions ? "SELECT resource_conditions($1,$2,$3,$4::jsonb)::text AS body" :
        "SELECT resource_archives($1,$2,$3,$4::jsonb)::text AS body",
        readResult, [fail](const drogon::orm::DrogonDbException &) {
            fail(503, "档案服务暂不可用，请刷新确认保存结果。");
        }, user["id"].asString(), id, operation, Json::writeString(writer, body));
}
}
void registerArchiveController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/admin/labs/{1}/history",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            archiveRequest(database, request, std::move(callback), id, "history");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}/conditions",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            archiveRequest(database, request, std::move(callback), id, "overview", true);
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}/conditions/{2}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id, std::string operation) {
            archiveRequest(database, request, std::move(callback), id, operation, true);
        }, {drogon::Post});
    drogon::app().registerHandler("/api/admin/labs/{1}/archives",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            archiveRequest(database, request, std::move(callback), id, "overview");
        }, {drogon::Get});
    drogon::app().registerHandler("/api/admin/labs/{1}/archives/{2}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id, std::string operation) {
            archiveRequest(database, request, std::move(callback), id, operation);
        }, {drogon::Post});
}
}
