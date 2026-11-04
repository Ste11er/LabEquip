#pragma once

#include <drogon/orm/DbClient.h>
#include <string>

namespace lab
{
void registerStudentAuthController(const drogon::orm::DbClientPtr &database,
                                   const std::string &adapterUrl,
                                   const std::string &adapterSecret);
}
