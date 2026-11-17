#pragma once

#include <drogon/orm/DbClient.h>

namespace lab
{
void registerAcceptanceController(const drogon::orm::DbClientPtr &database);
}
