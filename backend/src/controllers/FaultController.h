#pragma once

#include <drogon/orm/DbClient.h>

namespace lab
{
void registerFaultController(const drogon::orm::DbClientPtr &database);
}
