#include "controllers/HealthController.h"

#include <drogon/drogon.h>

int main()
{
    lab::registerHealthController();
    drogon::app().addListener("127.0.0.1", 8080).run();
}
