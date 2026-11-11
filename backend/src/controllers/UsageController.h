#pragma once

#include <drogon/orm/DbClient.h>

namespace lab
{
void registerUsageController(const drogon::orm::DbClientPtr &database);
}
