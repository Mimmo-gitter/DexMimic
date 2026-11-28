from app.core.electrical import adc_raw_to_volts, volts_to_flex_resistance_ohms
from app.models.calibration import CalibrationProfile
from app.schemas.calibration import (
    CalibrationChannelDrift,
    CalibrationChannelRead,
    CalibrationCompareResponse,
    CalibrationRead,
)


def enrich_calibration_profile(profile: CalibrationProfile) -> CalibrationRead:
    """Attach Ohm's law voltages and resistances derived from the linked glove's specs."""
    glove = profile.glove
    gain_fs = float(glove.adc_gain_fs_volts)
    vdd = float(glove.vdd_volts)
    pullup = float(glove.pullup_ohms)
    open_v = float(glove.open_fault_volts)
    short_v = float(glove.short_fault_volts)

    channels: list[CalibrationChannelRead] = []
    for cp in profile.channel_params:
        flat_v = adc_raw_to_volts(cp.flat_adc_raw, gain_fs)
        bent_v = adc_raw_to_volts(cp.bent_adc_raw, gain_fs)
        flat_r, flat_status = volts_to_flex_resistance_ohms(
            flat_v,
            vdd_volts=vdd,
            pullup_ohms=pullup,
            open_fault_volts=open_v,
            short_fault_volts=short_v,
        )
        bent_r, bent_status = volts_to_flex_resistance_ohms(
            bent_v,
            vdd_volts=vdd,
            pullup_ohms=pullup,
            open_fault_volts=open_v,
            short_fault_volts=short_v,
        )
        channels.append(
            CalibrationChannelRead(
                channel_id=cp.channel_id,
                channel_code=cp.channel.code,
                flat_adc_raw=cp.flat_adc_raw,
                bent_adc_raw=cp.bent_adc_raw,
                flat_voltage_v=flat_v,
                bent_voltage_v=bent_v,
                flat_resistance_ohm=flat_r,
                bent_resistance_ohm=bent_r,
                flat_sensor_status=flat_status,
                bent_sensor_status=bent_status,
                min_angle_deg=cp.min_angle_deg,
                max_angle_deg=cp.max_angle_deg,
                smoothing_alpha=cp.smoothing_alpha,
            )
        )

    return CalibrationRead(
        id=profile.id,
        operator_id=profile.operator_id,
        glove_id=profile.glove_id,
        profile_name=profile.profile_name,
        calibration_version=profile.calibration_version,
        notes=profile.notes,
        calibrated_at=profile.calibrated_at,
        channels=channels,
    )


def compare_calibration_profiles(
    base: CalibrationProfile,
    target: CalibrationProfile,
) -> CalibrationCompareResponse:
    """Compute per-channel longitudinal sensor drift between two calibration profiles (MF-2)."""
    base_dto = enrich_calibration_profile(base)
    target_dto = enrich_calibration_profile(target)

    base_map = {ch.channel_id: ch for ch in base_dto.channels}
    target_map = {ch.channel_id: ch for ch in target_dto.channels}
    common_ids = sorted(base_map.keys() & target_map.keys())

    drifts: list[CalibrationChannelDrift] = []
    for ch_id in common_ids:
        b = base_map[ch_id]
        t = target_map[ch_id]
        delta_flat_r = (
            round(t.flat_resistance_ohm - b.flat_resistance_ohm, 1)
            if t.flat_resistance_ohm is not None and b.flat_resistance_ohm is not None
            else None
        )
        delta_bent_r = (
            round(t.bent_resistance_ohm - b.bent_resistance_ohm, 1)
            if t.bent_resistance_ohm is not None and b.bent_resistance_ohm is not None
            else None
        )
        drifts.append(
            CalibrationChannelDrift(
                channel_id=ch_id,
                channel_code=b.channel_code,
                delta_flat_adc=t.flat_adc_raw - b.flat_adc_raw,
                delta_bent_adc=t.bent_adc_raw - b.bent_adc_raw,
                delta_flat_voltage_v=round(t.flat_voltage_v - b.flat_voltage_v, 4),
                delta_bent_voltage_v=round(t.bent_voltage_v - b.bent_voltage_v, 4),
                delta_flat_resistance_ohm=delta_flat_r,
                delta_bent_resistance_ohm=delta_bent_r,
            )
        )

    return CalibrationCompareResponse(
        base_calibration_id=base.id,
        target_calibration_id=target.id,
        base_version=base.calibration_version,
        target_version=target.calibration_version,
        glove_id=base.glove_id,
        channel_drifts=drifts,
    )
