package io.github.samihalonen68.lampo.data

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/** Paths are relative to the server address, e.g. https://example.com/lampo/ */
interface LampoApi {
    @POST("api/auth/login")
    suspend fun login(@Body body: LoginRequest): LoginResponse

    @GET("api/status")
    suspend fun status(): Status

    @POST("api/devices/{id}/zones/{zone}/target")
    suspend fun setZoneTarget(@Path("id") deviceId: String, @Path("zone") zone: Int, @Body body: TempBody): OkResponse

    @POST("api/devices/{id}/tank/target")
    suspend fun setTankTarget(@Path("id") deviceId: String, @Body body: TempBody): OkResponse

    @POST("api/devices/{id}/forced-hot-water")
    suspend fun setForcedHotWater(@Path("id") deviceId: String, @Body body: EnabledBody): OkResponse

    @POST("api/devices/{id}/power")
    suspend fun setPower(@Path("id") deviceId: String, @Body body: EnabledBody): OkResponse

    @POST("api/refresh")
    suspend fun refresh(): OkResponse

    @GET("api/alerts")
    suspend fun alerts(@Query("active") active: Boolean = false, @Query("limit") limit: Int = 100): List<Alert>

    @POST("api/alerts/ack")
    suspend fun acknowledge(@Body body: AckBody): AckResponse

    @POST("api/push/register")
    suspend fun pushRegister(@Body body: PushRegisterBody): PushRegisterResponse

    @POST("api/push/unregister")
    suspend fun pushUnregister(@Body body: PushTokenBody): OkResponse

    @POST("api/push/test")
    suspend fun pushTest(): PushTestResponse

    @GET("api/energy/daily")
    suspend fun energyDaily(@Query("days") days: Int = 30): EnergyDaily

    @POST("api/energy/refresh")
    suspend fun energyRefresh(): EnergyRefreshResponse

    @GET("api/spot/prices")
    suspend fun spotPrices(@Query("days") days: Int = 2): SpotPrices
}
