#pragma once
#include <drogon/orm/DbClient.h>
namespace lab
{
void registerArchiveController(const drogon::orm::DbClientPtr &database);
}
