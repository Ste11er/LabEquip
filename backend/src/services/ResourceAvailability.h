#pragma once

#include <drogon/orm/DbClient.h>
#include <json/json.h>
#include <functional>
#include <string>

namespace lab
{
void loadResourceAvailability(const drogon::orm::DbClientPtr &database,
                              const std::string &type, const std::string &id,
                              const std::string &date, const std::string &role,
                              const std::string &userId, const std::string &rescheduleId,
                              std::function<void(const Json::Value &)> success,
                              std::function<void()> failure);
}
