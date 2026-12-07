/** @file
 * @brief Annotation for functions shared by the CPU and CUDA backends.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

/// Marks an inline function usable both in host code and in CUDA device code.
/// Expands to nothing when not compiling with nvcc.
#ifdef __CUDACC__
#define CA_HOST_DEVICE __host__ __device__
#else
#define CA_HOST_DEVICE
#endif
