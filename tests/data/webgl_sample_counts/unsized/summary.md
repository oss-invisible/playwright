## launch-1 (variant ``): `EXT_color_buffer_float` enabled {}

renderer `ANGLE (Intel, Intel(R) HD Graphics Direct3D11 vs_5_0 ps_5_0), or similar`, MAX_SAMPLES 8

| format | list returned | getError after it | n=0 | n=1 | n=2 | n=4 | n=8 | n=9 |
|---|---|---|---|---|---|---|---|---|
| RGB (0x1907) | Int32Array [8, 4, 2, 1] | NO_ERROR | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM |
| RGBA (0x1908) | Int32Array [8, 4, 2, 1] | NO_ERROR | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM |
| RGB8 (0x8051) | Int32Array [8, 4, 2, 1] | NO_ERROR | NO_ERROR, rb=0 | NO_ERROR, rb=1 | NO_ERROR, rb=2 | NO_ERROR, rb=4 | NO_ERROR, rb=8 | INVALID_OPERATION |
| RGBA8 (0x8058) | Int32Array [8, 4, 2, 1] | NO_ERROR | NO_ERROR, rb=0 | NO_ERROR, rb=1 | NO_ERROR, rb=2 | NO_ERROR, rb=4 | NO_ERROR, rb=8 | INVALID_OPERATION |
| DEPTH_STENCIL (0x84f9) | Int32Array [] | INVALID_ENUM | NO_ERROR, rb=0 | INVALID_OPERATION | INVALID_OPERATION | INVALID_OPERATION | INVALID_OPERATION | INVALID_OPERATION |

## launch-2 (variant `?ext=1`): `EXT_color_buffer_float` enabled {'EXT_color_buffer_float': True}

renderer `ANGLE (Intel, Intel(R) HD Graphics Direct3D11 vs_5_0 ps_5_0), or similar`, MAX_SAMPLES 8

| format | list returned | getError after it | n=0 | n=1 | n=2 | n=4 | n=8 | n=9 |
|---|---|---|---|---|---|---|---|---|
| RGB (0x1907) | Int32Array [8, 4, 2, 1] | NO_ERROR | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM |
| RGBA (0x1908) | Int32Array [8, 4, 2, 1] | NO_ERROR | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM | INVALID_ENUM |
| RGB8 (0x8051) | Int32Array [8, 4, 2, 1] | NO_ERROR | NO_ERROR, rb=0 | NO_ERROR, rb=1 | NO_ERROR, rb=2 | NO_ERROR, rb=4 | NO_ERROR, rb=8 | INVALID_OPERATION |
| RGBA8 (0x8058) | Int32Array [8, 4, 2, 1] | NO_ERROR | NO_ERROR, rb=0 | NO_ERROR, rb=1 | NO_ERROR, rb=2 | NO_ERROR, rb=4 | NO_ERROR, rb=8 | INVALID_OPERATION |
| DEPTH_STENCIL (0x84f9) | Int32Array [] | INVALID_ENUM | NO_ERROR, rb=0 | INVALID_OPERATION | INVALID_OPERATION | INVALID_OPERATION | INVALID_OPERATION | INVALID_OPERATION |

