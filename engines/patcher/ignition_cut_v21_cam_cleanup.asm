; Entered after the stock BCLR sync bit and a four-state jump. Preserve the
; native PSW masking and CC13 request-clear times before settling short pulses.
base 0x6384
        nop
        nop
        bfldh PSW,#0xF0,#0xF0
        bclr 0xFF92.7
        cmp r4,#0x0E
        jmpr cc_EQ,bank_0e
        cmp r4,#0x31
        jmpr cc_NE,restore
        mov r4,0xFE80
        sub r4,0xFE52
        jmpr cc_EQ,elapsed_31
        cmp r4,0xF68C
        jmpr cc_ULE,restore
elapsed_31:
        bfldl 0xFF52,#0,#0x0F
        bfldl 0xFF54,#0,#0xFF
        bfldl 0xFFC0,#0x31,#0
        jmpr cc_UC,restore
bank_0e:
        mov r4,0xFE82
        sub r4,0xFE52
        jmpr cc_EQ,elapsed_0e
        cmp r4,0xF68C
        jmpr cc_ULE,restore
elapsed_0e:
        bfldh 0xFF52,#0xFF,#0
        bfldl 0xFF52,#0,#0xF0
        bfldl 0xFFC0,#0x0E,#0
restore:
        cmpb RH3,#2
        jmpr cc_NC,no_divide
        pop 0xFE0E
        pop 0xFE0C
no_divide:
        pop r4
        pop 0xFF0E
        pop CP
        reti
