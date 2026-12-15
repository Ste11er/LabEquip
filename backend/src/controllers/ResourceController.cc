#include "ResourceController.h"
#include "services/ResourceAvailability.h"
#include "lib/Date.h"

#include <drogon/drogon.h>
#include <algorithm>
#include <cctype>

namespace lab
{
namespace
{
using Callback = std::function<void(const drogon::HttpResponsePtr &)>;

void respond(const Callback &callback, int status, const Json::Value &body)
{
    auto response = drogon::HttpResponse::newHttpJsonResponse(body);
    response->setStatusCode(static_cast<drogon::HttpStatusCode>(status));
    response->addHeader("Cache-Control", "no-store");
    callback(response);
}

void error(const Callback &callback, int status, const std::string &message)
{
    Json::Value body;
    body["message"] = message;
    respond(callback, status, body);
}

bool loggedIn(const drogon::HttpRequestPtr &request, const Callback &callback)
{
    if (!request->session()->get<Json::Value>("user").isNull()) return true;
    error(callback, 401, "请先登录后查询资源。");
    return false;
}

}

void registerResourceController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/resources/{1}/{2}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback,
                   std::string type, std::string id) {
            if (!loggedIn(request, callback)) return;
            const auto user = request->session()->get<Json::Value>("user");
            const auto date = request->getParameter("date");
            const auto rescheduleId = request->getParameter("reschedule_id");
            if ((type != "laboratory" && type != "equipment") || id.empty() || id.size() > 18 ||
                !std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); }) ||
                (!date.empty() && !validDate(date)) || rescheduleId.size() > 18 ||
                !std::all_of(rescheduleId.begin(), rescheduleId.end(), [](unsigned char c) { return std::isdigit(c); }))
            {
                error(callback, 400, "资源类型、编号或日期无效，日期请使用 YYYY-MM-DD。");
                return;
            }
            loadResourceAvailability(database, type, id, date, user["role"].asString(),
                user["id"].asString(), rescheduleId,
                [callback](const Json::Value &body) {
                    if (body.isNull()) error(callback, 404, "未找到该资源。");
                    else respond(callback, 200, body);
                },
                [callback]() { error(callback, 503, "资源详情与时段暂不可用，请稍后重试。"); });
        }, {drogon::Get});
    drogon::app().registerHandler("/api/labs",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            if (!loggedIn(request, callback)) return;
            const auto user = request->session()->get<Json::Value>("user");
            const auto student = user["role"] == "student" ? user["id"].asString() : "";
            database->execSqlAsync(
                "SELECT id, code, name FROM laboratories WHERE ($1='' OR id IN "
                "(SELECT lab_id FROM student_bookable_resources(NULLIF($1,'')::bigint))) ORDER BY code",
                [callback](const drogon::orm::Result &rows) {
                    Json::Value body;
                    body["laboratories"] = Json::Value(Json::arrayValue);
                    for (const auto &row : rows)
                    {
                        Json::Value laboratory;
                        laboratory["id"] = row["id"].as<std::string>();
                        laboratory["code"] = row["code"].as<std::string>();
                        laboratory["name"] = row["name"].as<std::string>();
                        body["laboratories"].append(laboratory);
                    }
                    respond(callback, 200, body);
                },
                [callback](const drogon::orm::DrogonDbException &) {
                    error(callback, 503, "实验室列表暂不可用，请稍后重试。");
                }, student);
        }, {drogon::Get});

    drogon::app().registerHandler("/api/resources",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            if (!loggedIn(request, callback)) return;
            const auto user = request->session()->get<Json::Value>("user");
            const auto student = user["role"] == "student" ? user["id"].asString() : "";
            const auto laboratoryId = request->getParameter("lab_id");
            if (!laboratoryId.empty() && (laboratoryId.size() > 18 ||
                !std::all_of(laboratoryId.begin(), laboratoryId.end(),
                             [](unsigned char c) { return std::isdigit(c); })))
            {
                error(callback, 400, "实验室编号无效。");
                return;
            }
            auto name = request->getParameter("name");
            const auto first = name.find_first_not_of(" \t\r\n");
            name = first == std::string::npos ? "" :
                   name.substr(first, name.find_last_not_of(" \t\r\n") - first + 1);
            database->execSqlAsync(
                "WITH resources AS ("
                "SELECT 'laboratory' AS type, l.id, l.code, l.name, l.location, l.purpose, l.status, "
                "l.id AS laboratory_id, l.code AS laboratory_code, l.name AS laboratory_name, "
                "l.status AS laboratory_status FROM laboratories l "
                "UNION ALL "
                "SELECT 'equipment', e.id, e.code, e.name, l.location, e.purpose, e.status, "
                "l.id, l.code, l.name, l.status FROM equipment e "
                "JOIN laboratories l ON l.id=e.laboratory_id) "
                "SELECT * FROM resources WHERE ($1='' OR laboratory_id::text=$1) "
                "AND strpos(lower(name), lower($2)) > 0 "
                "AND ($3='' OR (type,id) IN "
                "(SELECT resource_type,resource_id FROM student_bookable_resources(NULLIF($3,'')::bigint))) "
                "ORDER BY laboratory_code, CASE WHEN type='laboratory' THEN 0 ELSE 1 END, code",
                [callback](const drogon::orm::Result &rows) {
                    Json::Value body;
                    body["resources"] = Json::Value(Json::arrayValue);
                    for (const auto &row : rows)
                    {
                        Json::Value resource;
                        for (const auto key : {"type", "id", "code", "name", "location", "purpose", "status"})
                            resource[key] = row[key].as<std::string>();
                        resource["laboratory"]["id"] = row["laboratory_id"].as<std::string>();
                        resource["laboratory"]["code"] = row["laboratory_code"].as<std::string>();
                        resource["laboratory"]["name"] = row["laboratory_name"].as<std::string>();
                        resource["laboratory"]["status"] = row["laboratory_status"].as<std::string>();
                        body["resources"].append(resource);
                    }
                    respond(callback, 200, body);
                },
                [callback](const drogon::orm::DrogonDbException &) {
                    error(callback, 503, "资源查询暂不可用，请稍后重试。");
                }, laboratoryId, name, student);
        }, {drogon::Get});
}
}
