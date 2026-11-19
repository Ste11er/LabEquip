cmake_minimum_required(VERSION 3.24)
project(lab_equipment_backend VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

include(FetchContent)
set(BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(BUILD_CTL OFF CACHE BOOL "" FORCE)
set(BUILD_TESTING OFF CACHE BOOL "" FORCE)
set(BUILD_YAML_CONFIG OFF CACHE BOOL "" FORCE)
FetchContent_Declare(
    drogon
    GIT_REPOSITORY https://github.com/drogonframework/drogon.git
    GIT_TAG v1.9.14
    GIT_SHALLOW TRUE
)
FetchContent_MakeAvailable(drogon)
find_package(OpenSSL REQUIRED COMPONENTS Crypto)

add_executable(lab_backend
    src/main.cc
    src/controllers/ArchiveController.cc
    src/controllers/HealthController.cc
    src/controllers/ResourceController.cc
    src/controllers/ReservationController.cc
    src/controllers/StudentAuthController.cc
    src/controllers/UsageController.cc
    src/controllers/HandoverController.cc
    src/controllers/AcceptanceController.cc
    src/controllers/FaultController.cc
    src/services/PasswordVerifier.cc
    src/services/ResourceAvailability.cc
)
target_include_directories(lab_backend PRIVATE src)
target_link_libraries(lab_backend PRIVATE Drogon::Drogon OpenSSL::Crypto)

if(MSVC)
    target_compile_options(lab_backend PRIVATE /W4)
else()
    target_compile_options(lab_backend PRIVATE -Wall -Wextra -Wpedantic)
endif()
