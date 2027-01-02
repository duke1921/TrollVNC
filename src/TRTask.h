#ifndef TRTask_h
#define TRTask_h

#import <Foundation/Foundation.h>
#import <spawn.h>

typedef NS_ENUM(NSInteger, TRTaskTerminationReason) {
    TRTaskTerminationReasonExit = 0,
    TRTaskTerminationReasonUncaughtSignal = 1,
};

/// Minimal native process task used by the manager watchdog.
/// The main application retains its separate Swift TaskProcess implementation.
@interface TRTask : NSObject

@property(nonatomic, strong) NSURL *executableURL;
@property(nonatomic, copy) NSArray<NSString *> *arguments;
@property(nonatomic, copy) NSDictionary<NSString *, NSString *> *environment;
@property(nonatomic, strong) NSURL *currentDirectoryURL;
@property(nonatomic, assign) uid_t userIdentifier;
@property(nonatomic, assign) gid_t groupIdentifier;
@property(nonatomic, assign) pid_t processGroupIdentifier;
@property(nonatomic, strong) id standardInput;
@property(nonatomic, strong) id standardOutput;
@property(nonatomic, strong) id standardError;
@property(nonatomic, copy) void (^terminationHandler)(TRTask *task);

@property(nonatomic, assign, readonly) pid_t processIdentifier;
@property(nonatomic, assign, readonly, getter=isRunning) BOOL running;
@property(nonatomic, assign, readonly) int32_t terminationStatus;
@property(nonatomic, assign, readonly) TRTaskTerminationReason terminationReason;

- (BOOL)launchAndReturnError:(NSError **)error;
- (void)interrupt;
- (void)terminate;
- (BOOL)suspend;
- (BOOL)resume;

@end

#endif /* TRTask_h */
