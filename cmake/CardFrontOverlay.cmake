# Draw the optional HD front over the native card after the fallback is complete.
set(card_front_source "${CMAKE_CURRENT_SOURCE_DIR}/build/reloc/tagforce/tagforce_funcs_059.c")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${card_front_source}")
file(READ "${card_front_source}" card_front_code)
set(card_front_entry "L_08051868: PSP_MARK(0x08051868u);")
string(FIND "${card_front_code}" "${card_front_entry}" card_front_at)
if(card_front_at EQUAL -1)
    message(FATAL_ERROR "Unexpected translation of the large card composer")
endif()
set(card_front_hook [=[
    {
        extern int32_t seto_ge_card_front_path(uint32_t texture_addr);
        const int32_t front = r_s5 && psp_read32(r_s5) == 0x2E47494Du
            ? seto_ge_card_front_path(r_s5 + 0x80u) : -1;
        if ((uint32_t)front < (1u << 27)) {
            const uint32_t caller = r_ra;
            const uint32_t sprite_size = 0x081016A8u;
            uint32_t native_size[4];
            for (unsigned i = 0; i < 4; i++)
                native_size[i] = psp_read32(sprite_size + 4u * i);
            /* The GE backend reads the HD path offset from the tagged sprite. */
            r_a0 = r_v0; /* Append to the list returned by the native composer. */
            r_a1 = 128;
            r_a2 = 64;
            r_a3 = 108;
            r_t0 = 154;
            psp_func_08036F84();
            r_a0 = r_v0;
            r_a1 = r_s4;
            r_a2 = r_s3;
            r_a3 = 0x5A17;
            r_t0 = 0x4000 | ((uint32_t)front & 0x1FFF);
            r_t1 = (uint32_t)front >> 13;
            r_t2 = r_t3 = 0;
            psp_func_08036D8C();
            for (unsigned i = 0; i < 4; i++)
                psp_write32(sprite_size + 4u * i, native_size[i]);
            r_ra = caller;
        }
    }
]=])
string(REPLACE "${card_front_entry}" "${card_front_entry}\n${card_front_hook}"
       card_front_code "${card_front_code}")
set(card_front_output "${CMAKE_CURRENT_BINARY_DIR}/card-front/tagforce_funcs_059.c")
if(EXISTS "${card_front_output}")
    file(READ "${card_front_output}" previous_card_front_code)
endif()
if(NOT card_front_code STREQUAL previous_card_front_code)
    file(WRITE "${card_front_output}" "${card_front_code}")
endif()
list(REMOVE_ITEM TAGFORCE_SOURCES "${card_front_source}")
list(APPEND TAGFORCE_SOURCES "${card_front_output}")
