#pragma once
#include <stdio.h>
#define PROBE_LOG(...) do { fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } while (0)
#define LOG_ERROR PROBE_LOG
#define LOG_INFO PROBE_LOG
#define LOG_WARNING PROBE_LOG
