; V21 coil observation ownership. CC6 supplies the actual P1 active-low mask.
; CC7 fires phase N while publishing phase N-1's Timer 2 capture, before the
; following task evaluates phase (foreground mirror - 2) modulo six.
base 0x3E840
        jmpa cc_UC,captured
        jmpa cc_UC,aggregate
        jmpa cc_UC,individual

; The native handler has already written both words and reset Timer 2.
; R2 still holds the status word address in the precise record it published.
; Preserve the completed native capture status in R0 and the live value in R1.
captured:
        bclr 0xFD02.12
        bset 0xFD02.1
        push r0
        mov r0,0xD834
        jmpr cc_NE,track_event
        movb RL0,0xD838
        jmpr cc_EQ,capture_end
track_event:
        movbz r0,0xFA80
        cmp r0,#5
        jmpr cc_UGT,reset_fire
        ; DPP2 already selects the crank/coil ROM tables. Each phase entry
        ; gives the published record bit, physical coil mask and next record
        ; pointer. The descriptor binds it to both native lookup tables.
        push r1
        shl r0,#2
        mov r1,[r0+#0xA380]
        mov r0,[r0+#0xA382]
        cmp r2,0xD836
        jmpr cc_NE,other_record
        mov 0xD836,r0
        movb RL0,0xD835
        jmpr cc_EQ,valid
        orb 0xD838,RL1
        jmpr cc_UC,fire
other_record:
        mov 0xD836,r0
valid:
        cplb RL1
        andb 0xD838,RL1
fire:
        andb RH1,0xD834
        movb 0xD835,RH1
        ; RH1 now contains exactly the set bits consumed from the mask.
        xorb 0xD834,RH1
        pop r1
capture_end:
        pop r0
        pop CP
        bfldh PSW,#0xF0,#0xF0
        reti
reset_fire:
        mov 0xD834,0xFF1C
        jmpr cc_UC,capture_end

; Stock fuel cuts, shutdown and the native debounce have already qualified.
; Skip the all-six electrical observation if one constituent is ineligible.
aggregate:
        movb RL2,0xFC9F
        cmpb RL2,#3
        jmpr cc_NE,individual
        ; CC7 may replace any constituent of the aggregate. Sample all six
        ; original current/status pairs coherently, and restore IEN before
        ; entering the native manager. The ordinary per-cylinder path remains live.
        push PSW
        bclr 0xFF10.11
        movb RL4,0xD838
        jmpr cc_NE,aggregate_skip
        movb RL4,0xFC84
        cmpb RL4,0x398
        jmpr cc_ULE,aggregate_low
        movb RL4,0xFC88
        cmpb RL4,0x398
        jmpr cc_ULE,aggregate_low
        movb RL4,0xFC8C
        cmpb RL4,0x398
        jmpr cc_ULE,aggregate_low
        movb RL4,0xFC90
        cmpb RL4,0x398
        jmpr cc_ULE,aggregate_low
        movb RL4,0xFC94
        cmpb RL4,0x398
        jmpr cc_ULE,aggregate_low
        movb RL4,0xFC98
        cmpb RL4,0x398
        jmpr cc_ULE,aggregate_low
        bset 0xFD08.15
        jmpr cc_UC,aggregate_status
aggregate_low:
        bclr 0xFD08.15
aggregate_status:
        movb RL4,0xFC85
        orb RL4,0xFC89
        orb RL4,0xFC8D
        orb RL4,0xFC91
        orb RL4,0xFC95
        orb RL4,0xFC99
        jmpr cc_NE,aggregate_skip
        pop PSW
        jmps 0x355DC
aggregate_skip:
        pop PSW

; Atomically snapshot the selected capture and its tag. CC7 can publish a
; newer sample while stock code interpolates the diagnostic threshold.
individual:
        cmp r9,#5
        jmpr cc_UGT,skip
        push PSW
        bclr 0xFF10.11
        movbz r4,0xD838
        shr r4,r9
        jb r4.0,skip_locked
        mov r4,r9
        shl r4,#2
        mov r5,[r4+#0xFC82]
        mov 0xD83A,r5
        movb RL5,[r4+#0xFC85]
        movb 0xD83C,RL5
        pop PSW
        movb RL4,0xF694
        jmps 0x35614
skip_locked:
        pop PSW
skip:
        jmps 0x35836
