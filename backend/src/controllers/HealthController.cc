#include "HealthController.h"

#include <drogon/drogon.h>
#include <functional>
#include <utility>

namespace lab
{
void registerHealthController()
{
    drogon::app().registerHandler(
        "/api/health",
        [](const drogon::HttpRequestPtr &,
           std::function<void(const drogon::HttpResponsePtr &)> &&callback) {
            Json::Value body;
            body["status"] = "ok";
            body["service"] = "lab-equipment-api";
            callback(drogon::HttpResponse::newHttpJsonResponse(body));
        },
        {drogon::Get});
}
}
